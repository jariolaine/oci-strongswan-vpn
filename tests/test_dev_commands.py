"""Offline regression tests for development commands; no Docker or Terraform calls."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DOCKER_MOCK = """import json, os, sys
args = sys.argv[1:]
with open(os.environ["MOCK_LOG"], "a") as out:
    print(json.dumps(args), file=out)
if args[:2] == ["image", "inspect"]:
    if args[-1] == "{{json .Config.Labels}}":
        labels = {
            "title": "StrongSwan OCI VPN",
            "description": "Dual-tunnel OCI IPsec VPN gateway with BIRD BGP and XFRM",
            "source": "https://github.com/jariolaine/oci-strongswan-vpn",
            "url": "https://github.com/jariolaine/oci-strongswan-vpn",
            "licenses": "MIT", "version": os.environ.get("MOCK_VERSION", "dev"),
            "revision": "unknown",
        }
        print(json.dumps({"org.opencontainers.image." + key: value for key, value in labels.items()}))
    else:
        print(os.environ.get("MOCK_PLATFORM", "linux/amd64"))
elif args[:2] == ["buildx", "build"]:
    sys.exit(int(os.environ.get("MOCK_BUILD_STATUS", "0")))
elif args and args[0] == "run":
    sys.exit(int(os.environ.get("MOCK_RUN_STATUS", "0")))
else:
    sys.exit(99)
"""
TERRAFORM_MOCK = """import json, os, pathlib, sys
args = sys.argv[1:]
assert args[0].startswith("-chdir=")
workdir = pathlib.Path(args[0].split("=", 1)[1])
with open(os.environ["MOCK_LOG"], "a") as out:
    print(json.dumps({
        "args": args,
        "files": sorted(p.name for p in workdir.iterdir()),
        "data": os.environ.get("TF_DATA_DIR"),
        "automation": os.environ.get("TF_IN_AUTOMATION"),
        "extra_flags": os.environ.get("TF_CLI_ARGS_init"),
    }), file=out)
if args[1] == os.environ.get("MOCK_FAIL"):
    sys.exit(7)
"""


class DevelopmentCommands(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.log = self.root / "commands.jsonl"
        self.env = os.environ.copy()
        for key in ("MAKEFLAGS", "MAKEOVERRIDES", "MFLAGS", "GNUMAKEFLAGS", "MAKELEVEL", "PLATFORM"):
            self.env.pop(key, None)
        self.env.update(PATH=str(self.bin) + os.pathsep + os.environ["PATH"],
                        MOCK_LOG=str(self.log), TMPDIR=str(self.root))
        self.mock("docker", DOCKER_MOCK)
        self.mock("terraform", TERRAFORM_MOCK)

    def mock(self, name, source):
        path = self.bin / name
        path.write_text("#!" + sys.executable + "\n" + source, encoding="utf-8")
        path.chmod(0o700)

    def invoke(self, args, cwd=ROOT, **env):
        return subprocess.run(args, cwd=cwd, env={**self.env, **env},
                              text=True, capture_output=True, check=False)

    def records(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def fixture(self):
        checkout = self.root / "fixture"
        (checkout / "scripts").mkdir(parents=True)
        tf = checkout / "terraform"
        tf.mkdir()
        shutil.copy2(ROOT / "scripts/check-terraform.sh", checkout / "scripts/check-terraform.sh")
        files = {
            "main.tf": "terraform {}\n",
            "docker.env.tftpl": "test\n",
            ".terraform.lock.hcl": "# lock\n",
            "terraform.tfvars": 'secret = "synthetic-test-only"\n',
            "terraform.tfstate": "synthetic-state",
            "test.tfplan": "synthetic-plan",
        }
        for name, content in files.items():
            (tf / name).write_text(content)
        (tf / ".terraform").mkdir()
        (tf / ".terraform" / "marker").write_text("do not touch")
        (checkout / ".env").write_text("SYNTHETIC=true\n")
        return checkout

    def test_default_help_calls_no_external_tools(self):
        result = self.invoke(["make"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("make ci", result.stdout)
        self.assertEqual(self.records(), [])

    def test_invalid_platform_stops_before_build(self):
        result = self.invoke(["make", "build", "PLATFORM=linux/386"])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.records(), [])

    def test_build_and_smoke_on_selected_platform(self):
        result = self.invoke(["make", "smoke", "PLATFORM=linux/arm64"],
                             MOCK_PLATFORM="linux/arm64")
        self.assertEqual(result.returncode, 0, result.stderr)
        build, inspect1, labels, inspect2, run = self.records()
        self.assertEqual(build, ["buildx", "build", "--platform", "linux/arm64",
                                 "--pull", "--load", "--file", "Dockerfile",
                                 "--tag", "strongswan-oci-vpn:ci", "."])
        self.assertEqual(inspect1, inspect2)
        self.assertEqual(labels, ["image", "inspect", "strongswan-oci-vpn:ci",
                                  "--format", "{{json .Config.Labels}}"])
        self.assertEqual(run, ["run", "--rm", "-i", "--platform", "linux/arm64",
                               "--network", "none", "--cap-drop", "ALL",
                               "--security-opt", "no-new-privileges",
                               "--entrypoint", "/bin/bash", "strongswan-oci-vpn:ci", "-s"])

    def test_build_failure_prevents_smoke(self):
        result = self.invoke(["make", "smoke"], MOCK_BUILD_STATUS="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.records()), 1)
        self.assertEqual(self.records()[0][:2], ["buildx", "build"])

    def test_wrong_platform_prevents_smoke(self):
        result = self.invoke(["make", "smoke", "PLATFORM=linux/arm64"],
                             MOCK_PLATFORM="linux/amd64")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.records()), 2)

    def test_wrong_development_metadata_prevents_smoke(self):
        result = self.invoke(["make", "smoke"], MOCK_VERSION="1.2.3")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Missing or mismatched OCI metadata", result.stderr)
        self.assertEqual(len(self.records()), 3)
        self.assertNotIn("run", [entry[0] for entry in self.records()])

    def test_smoke_failure_propagates(self):
        result = self.invoke(["make", "smoke"], MOCK_RUN_STATUS="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.records()[-1][0], "run")

    def test_scan_failure_preserves_reports(self):
        checkout = self.root / "scan-fixture"
        (checkout / "scripts").mkdir(parents=True)
        (checkout / "tests").mkdir()
        shutil.copy2(ROOT / "Makefile", checkout / "Makefile")
        shutil.copy2(ROOT / "scripts/image_metadata.py", checkout / "scripts/image_metadata.py")
        (checkout / "tests/container-smoke.sh").write_text("#!/bin/bash\n")
        (checkout / "scripts/install-trivy.sh").write_text(
            'mkdir -p "$1"; touch "$1/trivy"\n')
        (checkout / "scripts/scan-container.sh").write_text(
            'mkdir -p "$3"; echo blocked > "$3/report.txt"; exit 1\n')
        result = self.invoke(["make", "scan"], cwd=checkout)
        self.assertNotEqual(result.returncode, 0)
        reports = [line.split(": ", 1)[1] for line in result.stdout.splitlines()
                   if line.startswith("Trivy reports: ")]
        self.assertEqual(len(reports), 1)
        self.assertEqual((Path(reports[0]) / "report.txt").read_text(), "blocked\n")

    def test_terraform_uses_isolated_sources_only(self):
        checkout = self.fixture()
        result = self.invoke(["bash", "scripts/check-terraform.sh"], cwd=checkout,
                             TF_DATA_DIR=str(checkout / "terraform/.terraform"),
                             TF_CLI_ARGS_init="-upgrade")
        self.assertEqual(result.returncode, 0, result.stderr)
        fmt, init, validate = self.records()
        expected = [".terraform.lock.hcl", "docker.env.tftpl", "main.tf"]
        for entry in (fmt, init, validate):
            self.assertEqual(entry["files"], expected)
            workdir = Path(entry["args"][0].split("=", 1)[1])
            self.assertNotEqual(workdir, checkout / "terraform")
            self.assertEqual(entry["data"], str(workdir / ".terraform"))
            self.assertEqual(entry["automation"], "true")
            self.assertIsNone(entry["extra_flags"])
            self.assertFalse(workdir.exists(), "temporary copy not removed")
        self.assertEqual(fmt["args"][1:], ["fmt", "-check", "-diff", "-recursive"])
        self.assertEqual(init["args"][1:], ["init", "-backend=false", "-input=false", "-lockfile=readonly", "-no-color"])
        self.assertEqual(validate["args"][1:], ["validate", "-no-color"])
        self.assertEqual((checkout / "terraform/.terraform/marker").read_text(), "do not touch")
        self.assertEqual((checkout / "terraform/terraform.tfstate").read_text(), "synthetic-state")
        self.assertEqual((checkout / "terraform/terraform.tfvars").read_text(),
                         'secret = "synthetic-test-only"\n')
        self.assertEqual((checkout / ".env").read_text(), "SYNTHETIC=true\n")

    def test_terraform_failure_stops_and_cleans_up(self):
        checkout = self.fixture()
        result = self.invoke(["bash", "scripts/check-terraform.sh"], cwd=checkout, MOCK_FAIL="init")
        self.assertEqual(result.returncode, 7)
        records = self.records()
        self.assertEqual([entry["args"][1] for entry in records], ["fmt", "init"])
        self.assertFalse(Path(records[0]["args"][0].split("=", 1)[1]).exists())


if __name__ == "__main__":
    unittest.main()
