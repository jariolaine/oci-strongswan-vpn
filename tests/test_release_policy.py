"""Offline regression tests for release preflight and image identity."""
import contextlib
import io
import pathlib
import subprocess
import tempfile
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
from check_release import (api_pages, published_platforms, require_release_context,
                           require_main_ci, require_platform_manifest)

REPO = "jariolaine/oci-strongswan-vpn"
SHA = "a" * 40
D1 = "sha256:" + "1" * 64
D2 = "sha256:" + "2" * 64
D3 = "sha256:" + "3" * 64


class MainCITests(unittest.TestCase):
    def run_record(self, **overrides):
        return dict({
            "head_sha": SHA, "head_branch": "main", "event": "push",
            "head_repository": {"full_name": REPO},
            "id": 100, "run_attempt": 2, "created_at": "2026-12-17T00:00:00Z",
            "status": "completed", "conclusion": "success",
        }, **overrides)

    def gate(self, **overrides):
        return dict({"name": "CI required", "status": "completed",
                     "conclusion": "success"}, **overrides)

    def check(self, runs, jobs):
        calls = []
        def api(endpoint, collection, **params):
            calls.append((endpoint, collection, params))
            return runs if collection == "workflow_runs" else jobs
        with contextlib.redirect_stdout(io.StringIO()):
            require_main_ci(REPO, SHA, "main", api=api)
        return calls

    def test_run_identity_and_attempt(self):
        calls = self.check([self.run_record()], [self.gate()])
        self.assertEqual(calls, [
            (f"repos/{REPO}/actions/workflows/ci.yml/runs", "workflow_runs",
             {"branch": "main", "head_sha": SHA}),
            (f"repos/{REPO}/actions/runs/100/attempts/2/jobs", "jobs", {}),
        ])

    def test_manual_main_accepted(self):
        self.check([self.run_record(event="workflow_dispatch")], [self.gate()])

    def test_wrong_commit_branch_event_or_repo_rejected(self):
        for overrides in ({"head_sha": "b" * 40}, {"head_branch": "feature"},
                          {"event": "pull_request"},
                          {"head_repository": {"full_name": "fork/repo"}}):
            with self.subTest(overrides=overrides), self.assertRaisesRegex(RuntimeError, "No default-branch"):
                self.check([self.run_record(**overrides)], [self.gate()])

    def test_newest_applicable_failure_blocks_older_success(self):
        older = self.run_record()
        for status, conclusion in (("completed", "failure"), ("completed", "cancelled"),
                                   ("in_progress", None), ("queued", None)):
            newer = self.run_record(id=101, created_at="2026-12-17T00:01:00Z",
                                    status=status, conclusion=conclusion)
            with self.subTest(status=status, conclusion=conclusion), self.assertRaisesRegex(RuntimeError, "require success"):
                self.check([older, newer], [self.gate()])

    def test_missing_skipped_failed_or_duplicate_gate_rejected(self):
        for jobs in ([], [self.gate(conclusion="skipped")],
                     [self.gate(conclusion="failure")],
                     [self.gate(status="in_progress", conclusion=None)],
                     [self.gate(), self.gate()]):
            with self.subTest(jobs=jobs), self.assertRaisesRegex(RuntimeError, "lacks successful"):
                self.check([self.run_record()], jobs)

    def test_irrelevant_newer_pr_not_selected(self):
        calls = self.check([self.run_record(),
                            self.run_record(event="pull_request", id=101,
                                            created_at="2026-12-17T00:01:00Z")],
                           [self.gate()])
        self.assertIn("/runs/100/attempts/2/jobs", calls[-1][0])

    @patch("subprocess.run")
    def test_api_pagination(self, run):
        run.return_value.stdout = '{"jobs":[{"id":1}]}\n{"jobs":[{"id":2}]}\n'
        self.assertEqual(api_pages("endpoint", "jobs"), [{"id": 1}, {"id": 2}])
        self.assertIn("--paginate", run.call_args.args[0])
        run.return_value.stdout = '{"error":"unavailable"}'
        with self.assertRaises(RuntimeError):
            api_pages("endpoint", "jobs")


class PlatformManifestTests(unittest.TestCase):
    def setUp(self):
        self.manifest = {"schemaVersion": 2, "config": {"digest": D2},
                         "layers": [{"digest": D3}]}

    def test_classic_and_containerd_image_stores(self):
        with contextlib.redirect_stdout(io.StringIO()):
            require_platform_manifest(self.manifest, D1, D1)
            require_platform_manifest(self.manifest, D1, D2)

    def test_wrong_image_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "does not reference"):
            require_platform_manifest(self.manifest, D1, D3)

    def test_index_and_malformed_manifest_rejected(self):
        for manifest in ({"schemaVersion": 2, "manifests": []},
                         {"schemaVersion": 2, "config": {}, "layers": []},
                         {"schemaVersion": 1, "config": {"digest": D2}, "layers": []},
                         {"schemaVersion": 2, "config": {"digest": D2}, "layers": {}},
                         {"schemaVersion": 2, "config": {"digest": D2}, "layers": [], "manifests": []}):
            with self.subTest(manifest=manifest), self.assertRaises(RuntimeError):
                require_platform_manifest(manifest, D1, D1)

    def test_invalid_digest_rejected(self):
        with self.assertRaises(ValueError):
            require_platform_manifest(self.manifest, "invalid", D2)


class ReleaseContextTests(unittest.TestCase):
    def context(self, **overrides):
        return dict({
            "event": "release", "action": "published", "prerelease": "false",
            "tag": "v1.0.6", "ref": "refs/tags/v1.0.6", "commit": SHA,
            "default_branch": "main",
        }, **overrides)

    def test_bad_release_metadata(self):
        for overrides in ({"event": "push"}, {"action": "created"},
                          {"prerelease": "true"}, {"tag": "v1.02.3"},
                          {"tag": "v1.0.6-rc.1"}, {"ref": "refs/heads/main"},
                          {"commit": "abc"}, {"default_branch": ""}):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                require_release_context(**self.context(**overrides))

    def test_wrong_checkout_and_ancestry(self):
        with tempfile.TemporaryDirectory() as directory:
            def git(args, **kwargs):
                return subprocess.run(args, cwd=directory, **kwargs)

            def command(*args):
                return git(["git", *args], check=True, capture_output=True,
                           text=True).stdout.strip()

            command("init", "--initial-branch=main")
            command("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "commit", "--allow-empty", "-m", "base")
            base = command("rev-parse", "HEAD")
            command("update-ref", "refs/remotes/origin/main", base)
            with contextlib.redirect_stdout(io.StringIO()):
                require_release_context(**self.context(commit=base), git=git)
            with self.assertRaisesRegex(RuntimeError, "HEAD does not match"):
                require_release_context(**self.context(), git=git)
            command("switch", "-c", "feature")
            command("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "commit", "--allow-empty", "-m", "feature")
            feature = command("rev-parse", "HEAD")
            with self.assertRaisesRegex(RuntimeError, "not an ancestor"):
                require_release_context(**self.context(commit=feature), git=git)
            with self.assertRaisesRegex(RuntimeError, "Could not verify"):
                require_release_context(**self.context(commit=feature, default_branch="missing"), git=git)


class PublishedPlatformsTests(unittest.TestCase):
    def descriptor(self, arch, digest, os="linux"):
        return {"platform": {"architecture": arch, "os": os}, "digest": digest}

    def index(self, *descriptors):
        return {"schemaVersion": 2, "manifests": list(descriptors)}

    def test_distinct_platforms_with_attestation(self):
        index = self.index(self.descriptor("amd64", D1),
                           self.descriptor("arm64", D2),
                           self.descriptor("unknown", D3, "unknown"))
        self.assertEqual(published_platforms(index), {"amd64": D1, "arm64": D2})

    def test_missing_duplicate_and_bad_descriptors(self):
        amd = self.descriptor("amd64", D1)
        arm = self.descriptor("arm64", D2)
        for index in (self.index(amd), self.index(amd, arm, arm),
                      self.index(amd, self.descriptor("arm64", D1)),
                      self.index(amd, self.descriptor("arm64", "invalid")),
                      self.index(amd, arm, {}),
                      self.index(amd, self.descriptor("arm64", D2, "windows")),
                      {"schemaVersion": 2, "config": {}},
                      {"schemaVersion": 1, "manifests": [amd, arm]}):
            with self.subTest(index=index), self.assertRaises(RuntimeError):
                published_platforms(index)


if __name__ == "__main__":
    unittest.main()
