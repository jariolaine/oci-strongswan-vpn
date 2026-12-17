"""Offline regression tests for the CI-only Trivy installer and scanner."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
IMAGE_ID = "sha256:" + "a" * 64
OTHER_ID = "sha256:" + "b" * 64
IMAGE = "strongswan-oci-vpn:security"

FAKE_DOCKER = """#!/usr/bin/env python3
import os
from pathlib import Path
import sys
assert sys.argv[1:] == ["image", "inspect", os.environ["IMAGE"], "--format", "{{.Id}}"]
if os.environ.get("DOCKER_FAIL"):
    sys.exit(2)
print(Path(os.environ["IMAGE_STATE"]).read_text())
"""

FAKE_TRIVY = """#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys
args = sys.argv[1:]
def option(key):
    return args[args.index(key) + 1]
fmt = option("--format")
with open(os.environ["CALL_LOG"], "a") as log:
    log.write(json.dumps(args) + "\\n")
if os.environ.get("FAIL_AT") == fmt:
    sys.exit(7)
if os.environ.get("MISSING_AT") != fmt:
    content = {
        "cyclonedx": '{"bomFormat":"CycloneDX","specVersion":"1.6"}',
        "json": '{"SchemaVersion":2,"Results":[]}',
        "table": "Total: 0 (HIGH: 0, CRITICAL: 0)\\n",
    }[fmt]
    if os.environ.get("MALFORMED_AT") == fmt:
        content = '{"invalid":true}'
    if fmt == "table" and os.environ.get("BLOCK"):
        content = "Total: 1 (HIGH: 1, CRITICAL: 0)\\n"
    Path(option("--output")).write_text(content)
if os.environ.get("CHANGE_AT") == fmt:
    Path(os.environ["IMAGE_STATE"]).write_text("sha256:" + "b" * 64)
if fmt == "table" and os.environ.get("BLOCK"):
    sys.exit(1)
"""

FAKE_CURL = """#!/usr/bin/env python3
import os
from pathlib import Path
import shutil
import sys
args = sys.argv[1:]
i = args.index("--output")
url = args[i - 1]
name = url.rsplit("/", 1)[-1]
assert url.startswith("https://github.com/aquasecurity/trivy/releases/download/v0.77.0/")
with open(os.environ["DOWNLOAD_LOG"], "a") as log:
    log.write(name + "\\n")
shutil.copyfile(Path(os.environ["ASSETS"]) / name, args[i + 1])
"""


def executable(path, text):
    path.write_text(text)
    path.chmod(0o755)
    return path


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        executable(self.bin / "docker", FAKE_DOCKER)
        self.trivy = executable(self.bin / "trivy", FAKE_TRIVY)
        self.state = self.root / "image-id"
        self.state.write_text(IMAGE_ID)
        self.log = self.root / "calls.jsonl"
        self.reports = self.root / "reports"
        self.env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}",
                        TMPDIR=str(self.root), IMAGE=IMAGE, IMAGE_STATE=str(self.state),
                        CALL_LOG=str(self.log))

    def scan(self, **env):
        return subprocess.run(
            ["bash", str(ROOT / "scripts/scan-container.sh"), str(self.trivy),
             IMAGE, str(self.reports)],
            env=dict(self.env, **env), text=True, capture_output=True, check=False,
        )

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def test_complete_reports_and_consistent_database(self):
        result = self.scan()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.reports / "image-id.txt").read_text().strip(), IMAGE_ID)
        self.assertEqual(sorted(path.name for path in self.reports.iterdir()),
                         ["fixable-high-critical.txt", "image-id.txt", "sbom.cdx.json", "vulnerabilities.json"])
        calls = self.calls()
        self.assertEqual([args[args.index("--format") + 1] for args in calls],
                         ["cyclonedx", "json", "table"])
        for args in calls:
            self.assertEqual(args[args.index("--image-src") + 1], "docker")
            self.assertEqual(args[-1], IMAGE)
        cache = calls[0][calls[0].index("--cache-dir") + 1]
        self.assertTrue(all(args[args.index("--cache-dir") + 1] == cache for args in calls))
        self.assertFalse(Path(cache).exists())
        self.assertNotIn("--skip-db-update", calls[0])
        self.assertIn("--skip-db-update", calls[1])
        self.assertIn("--skip-db-update", calls[2])
        self.assertIn("--ignore-unfixed=false", calls[1])
        self.assertIn("UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL", calls[1])
        self.assertIn("--ignore-unfixed", calls[2])
        self.assertIn("HIGH,CRITICAL", calls[2])
        self.assertEqual(calls[2][calls[2].index("--exit-code") + 1], "1")

    def test_blocking_findings_preserve_reports_and_fail(self):
        result = self.scan(BLOCK="yes")
        self.assertEqual(result.returncode, 1)
        self.assertIn("HIGH: 1", result.stdout)
        self.assertTrue((self.reports / "sbom.cdx.json").is_file())
        self.assertTrue((self.reports / "vulnerabilities.json").is_file())
        self.assertIn("HIGH: 1", (self.reports / "fixable-high-critical.txt").read_text())

    def test_database_or_scanner_failure_is_fatal(self):
        result = self.scan(FAIL_AT="cyclonedx")
        self.assertEqual(result.returncode, 7)
        self.assertEqual(len(self.calls()), 1)
        self.assertTrue((self.reports / "image-id.txt").is_file())

    def test_report_scan_failure_is_fatal(self):
        result = self.scan(FAIL_AT="json")
        self.assertEqual(result.returncode, 7)
        self.assertEqual(len(self.calls()), 2)
        self.assertTrue((self.reports / "sbom.cdx.json").is_file())

    def test_missing_blocking_report_fails_even_if_scanner_passes(self):
        result = self.scan(MISSING_AT="table")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Missing or empty security report", result.stderr)

    def test_missing_sbom_stops_before_gate(self):
        result = self.scan(MISSING_AT="cyclonedx")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.calls()), 1)

    def test_malformed_report_stops_before_gate(self):
        result = self.scan(MALFORMED_AT="json")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.calls()), 2)

    def test_image_changes_during_scan(self):
        result = self.scan(CHANGE_AT="cyclonedx")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("identity changed", result.stderr)
        self.assertEqual(len(self.calls()), 1)

    def test_image_changes_during_gate(self):
        result = self.scan(CHANGE_AT="table")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("identity changed", result.stderr)
        self.assertEqual(len(self.calls()), 3)

    def test_missing_local_image_never_scans_remote(self):
        result = self.scan(DOCKER_FAIL="yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_existing_reports_refused(self):
        self.reports.mkdir()
        (self.reports / "vulnerabilities.json").write_text("old report")
        result = self.scan()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Refusing to overwrite", result.stderr)
        self.assertEqual(self.calls(), [])


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.assets = self.root / "assets"
        self.assets.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.dest = self.root / "install"
        self.log = self.root / "downloads"
        executable(self.bin / "curl", FAKE_CURL)
        executable(self.bin / "uname", '#!/bin/sh\nprintf "%s\\n" "$FAKE_ARCH"\n')
        self.env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}",
                        TMPDIR=str(self.root), ASSETS=str(self.assets), DOWNLOAD_LOG=str(self.log))
        checksums = []
        for platform in ("Linux-64bit", "Linux-ARM64"):
            name = f"trivy_0.77.0_{platform}.tar.gz"
            archive = self.assets / name
            binary = b"#!/bin/sh\nprintf 'Version: 0.77.0\\n'\n"
            with tarfile.open(archive, "w:gz") as tar:
                info = tarfile.TarInfo("trivy")
                info.size = len(binary)
                info.mode = 0o755
                tar.addfile(info, io.BytesIO(binary))
            checksums.append(f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {name}\n")
        self.checksums = self.assets / "trivy_0.77.0_checksums.txt"
        self.checksums.write_text("".join(checksums))
        # Substitute only the checksum-file pin in a temporary test copy.
        # The real script always uses the upstream pin; all verification is real.
        fixture_sha = hashlib.sha256(self.checksums.read_bytes()).hexdigest()
        source = (ROOT / "scripts/install-trivy.sh").read_text()
        self.assertIn("readonly version=0.77.0", source)
        self.assertIn("8bae635124385ea8e63dfbf5308ea30df8de6326a01be38368360b67de65977a", source)
        self.installer = self.root / "install-trivy.sh"
        self.installer.write_text(re.sub(r"readonly checksums_sha=[a-f0-9]{64}",
                                         f"readonly checksums_sha={fixture_sha}", source))

    def install(self, arch):
        return subprocess.run(["bash", str(self.installer), str(self.dest)],
                              env=dict(self.env, FAKE_ARCH=arch), text=True,
                              capture_output=True, check=False)

    def test_amd64_verified_install(self):
        result = self.install("x86_64")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Version: 0.77.0", result.stdout)
        self.assertEqual(self.log.read_text().splitlines(),
                         ["trivy_0.77.0_checksums.txt", "trivy_0.77.0_Linux-64bit.tar.gz"])
        self.assertTrue(os.access(self.dest / "trivy", os.X_OK))

    def test_arm64_verified_install(self):
        result = self.install("aarch64")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("trivy_0.77.0_Linux-ARM64.tar.gz", self.log.read_text())

    def test_modified_checksum_file_rejected(self):
        with self.checksums.open("a") as file:
            file.write("tampered\n")
        result = self.install("x86_64")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.log.read_text().splitlines(), ["trivy_0.77.0_checksums.txt"])
        self.assertFalse(self.dest.exists())

    def test_modified_archive_rejected(self):
        with (self.assets / "trivy_0.77.0_Linux-64bit.tar.gz").open("ab") as file:
            file.write(b"tampered")
        result = self.install("x86_64")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.dest.exists())

    def test_unsupported_architecture_rejected_before_download(self):
        result = self.install("riscv64")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.log.exists())


if __name__ == "__main__":
    unittest.main()
