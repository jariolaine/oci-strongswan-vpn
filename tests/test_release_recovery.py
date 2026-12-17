"""Offline release recovery and interrupted-promotion regression tests."""
import copy
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import image_metadata as oci
from promote_release import promote
from recover_release import (
    CYCLONEDX, PROVENANCE, checkpoint, discover, references,
    verify_attestation, verify_recovery,
)

IMAGE = "ghcr.io/jariolaine/oci-strongswan-vpn"
VERSION = "1.2.3"
COMMIT = "a" * 40
INDEX = "sha256:" + "b" * 64
AMD64 = "sha256:" + "c" * 64
ARM64 = "sha256:" + "d" * 64
OTHER = "sha256:" + "e" * 64
TAGS = references(VERSION, COMMIT)
CHECKPOINT = "verified-index-v1.2.3"


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tags = {INDEX: INDEX, OTHER: OTHER}
        self.writes = []

    def resolve(self, tag):
        return self.tags.get(tag)

    def copy(self, image, digest, tag):
        self.assertEqual(image, IMAGE)
        self.writes.append((tag, digest))
        self.tags[tag] = digest

    def discover(self):
        return discover(VERSION, COMMIT, self.resolve)

    def checkpoint(self, digest=INDEX, copy=None):
        checkpoint(IMAGE, VERSION, COMMIT, digest,
                   self.resolve, copy or self.copy)

    def test_fresh_release(self):
        self.assertEqual(TAGS, (VERSION, "v" + VERSION, "sha-" + COMMIT, CHECKPOINT))
        self.assertIsNone(self.discover())
        # Moving aliases and unverified build candidates never select recovery.
        self.tags.update({"latest": OTHER, "candidate-index-123-1": INDEX})
        self.assertIsNone(self.discover())
        self.assertEqual(self.writes, [])

    def test_any_existing_fixed_alias_or_checkpoint_selects_same_digest(self):
        for tag in TAGS:
            with self.subTest(tag=tag):
                self.tags[tag] = INDEX
                self.assertEqual(self.discover(), INDEX)
                del self.tags[tag]
        self.tags.update(dict.fromkeys(TAGS, INDEX))
        self.assertEqual(self.discover(), INDEX)
        self.assertEqual(self.writes, [])

    def test_conflicting_fixed_aliases_or_checkpoint_fail(self):
        for tag in TAGS[1:]:
            with self.subTest(tag=tag):
                self.tags[VERSION] = INDEX
                self.tags[tag] = OTHER
                with self.assertRaisesRegex(RuntimeError, "Conflicting"):
                    self.discover()
                with self.assertRaisesRegex(RuntimeError, "Conflicting"):
                    self.checkpoint()
                self.assertEqual(self.writes, [])
                del self.tags[tag]

    def test_unavailable_digest_and_invalid_digest_fail(self):
        self.tags[VERSION] = INDEX
        del self.tags[INDEX]
        with self.assertRaisesRegex(RuntimeError, "not readable"):
            self.discover()
        self.tags[VERSION] = "not-a-digest"
        with self.assertRaisesRegex(RuntimeError, "Invalid digest"):
            self.discover()

    def test_registry_failure_is_not_missing_reference(self):
        def error(tag):
            raise OSError("registry unavailable")
        with self.assertRaises(OSError):
            discover(VERSION, COMMIT, error)

    def test_invalid_version_or_commit_rejected_before_io(self):
        def no_io(tag):
            self.fail("Registry lookup for invalid release")
        for version, commit in (("v1.2.3", COMMIT), ("1.02.3", COMMIT),
                                (VERSION, "a" * 7)):
            with self.subTest(version=version, commit=commit):
                with self.assertRaises(ValueError):
                    discover(version, commit, no_io)

    def test_checkpoint_creation_and_idempotence(self):
        self.checkpoint()
        self.assertEqual(self.writes, [(CHECKPOINT, INDEX)])
        self.assertEqual(self.discover(), INDEX)
        self.checkpoint()
        self.assertEqual(self.writes, [(CHECKPOINT, INDEX)])

    def test_checkpoint_after_existing_fixed_alias(self):
        self.tags[VERSION] = INDEX
        self.checkpoint()
        self.assertEqual(self.writes, [(CHECKPOINT, INDEX)])
        self.assertEqual(self.discover(), INDEX)

    def test_checkpoint_never_replaces_existing_digest(self):
        for tag in TAGS:
            with self.subTest(tag=tag):
                self.tags[tag] = OTHER
                with self.assertRaisesRegex(RuntimeError, "Refusing to replace"):
                    self.checkpoint()
                self.assertEqual(self.writes, [])
                del self.tags[tag]

    def test_checkpoint_copy_must_preserve_digest(self):
        with self.assertRaisesRegex(RuntimeError, "did not preserve"):
            self.checkpoint(copy=lambda image, digest, tag: self.tags.update({tag: OTHER}))

    def test_interrupted_promotion_resumes_original_index(self):
        self.checkpoint()

        def interrupted_copy(image, digest, tag):
            if tag == "sha-" + COMMIT:
                raise OSError("simulated push failure")
            self.copy(image, digest, tag)

        with self.assertRaises(OSError):
            promote(IMAGE, VERSION, COMMIT, INDEX, True, self.resolve, interrupted_copy)
        self.assertEqual(self.tags[VERSION], INDEX)
        self.assertEqual(self.tags["v" + VERSION], INDEX)
        self.assertNotIn("latest", self.tags)
        self.assertEqual(self.discover(), INDEX)
        # A rebuilt index must still be rejected without additional writes.
        writes = self.writes.copy()
        with self.assertRaises(RuntimeError):
            self.checkpoint(OTHER)
        with self.assertRaises(RuntimeError):
            promote(IMAGE, VERSION, COMMIT, OTHER, True, self.resolve, self.copy)
        self.assertEqual(self.writes, writes)
        self.checkpoint()
        promote(IMAGE, VERSION, COMMIT, self.discover(), True, self.resolve, self.copy)
        for tag in (*TAGS, "1.2", "1", "latest"):
            self.assertEqual(self.tags[tag], INDEX)
        # Neither the checkpoint nor the first two aliases were rewritten.
        for tag in (CHECKPOINT, VERSION, "v" + VERSION):
            self.assertEqual(self.writes.count((tag, INDEX)), 1)

    def test_recover_non_latest_leaves_moving_aliases_unchanged(self):
        self.tags.update({"1": OTHER, "1.2": OTHER, "latest": OTHER,
                          CHECKPOINT: INDEX})
        promote(IMAGE, VERSION, COMMIT, self.discover(), False, self.resolve, self.copy)
        for tag in ("1", "1.2", "latest"):
            self.assertEqual(self.tags[tag], OTHER)


class AttestationTests(unittest.TestCase):
    def setUp(self):
        index = {
            "schemaVersion": 2, "mediaType": oci.OCI_INDEX,
            "annotations": oci.metadata(oci.SOURCE, VERSION, COMMIT, release=True),
            "manifests": [
                {"mediaType": oci.OCI_MANIFEST, "digest": digest, "size": 1234,
                 "platform": {"os": "linux", "architecture": arch}}
                for arch, digest in (("amd64", AMD64), ("arm64", ARM64))
            ],
        }
        child = {"schemaVersion": 2, "mediaType": oci.OCI_MANIFEST,
                 "config": {"digest": OTHER}, "layers": []}
        self.manifests = {INDEX: index, AMD64: copy.deepcopy(child), ARM64: copy.deepcopy(child)}
        self.attestations = []

    def inspect(self, image, digest):
        self.assertEqual(image, IMAGE)
        return self.manifests[digest]

    def attest(self, image, digest, version, commit, workflow, predicate):
        self.assertEqual((image, version, commit), (IMAGE, VERSION, COMMIT))
        self.attestations.append((digest, workflow, predicate))

    def verify(self, attest=None):
        verify_recovery(IMAGE, VERSION, COMMIT, INDEX, self.inspect, attest or self.attest)

    def test_all_five_attestations_required(self):
        self.verify()
        self.assertEqual(self.attestations, [
            (INDEX, "release.yml", PROVENANCE),
            (AMD64, "release-build.yml", PROVENANCE),
            (AMD64, "release-build.yml", CYCLONEDX),
            (ARM64, "release-build.yml", PROVENANCE),
            (ARM64, "release-build.yml", CYCLONEDX),
        ])

    def test_incorrect_metadata_rejected_before_attestation(self):
        index = self.manifests[INDEX]
        for key in ("version", "revision", "source", "licenses"):
            with self.subTest(key=key):
                previous = index["annotations"][oci.PREFIX + key]
                index["annotations"][oci.PREFIX + key] = "wrong"
                with self.assertRaises(ValueError):
                    self.verify()
                self.assertEqual(self.attestations, [])
                index["annotations"][oci.PREFIX + key] = previous

    def test_missing_or_unexpected_architecture(self):
        self.manifests[INDEX]["manifests"].pop()
        with self.assertRaises(RuntimeError):
            self.verify()
        self.assertEqual(self.attestations, [])

    def test_extra_platform_descriptor_rejected(self):
        index = self.manifests[INDEX]
        index["manifests"].append({"platform": {"os": "unknown", "architecture": "unknown"}})
        with self.assertRaises(ValueError):
            self.verify()
        self.assertEqual(self.attestations, [])

    def test_non_oci_child_rejected(self):
        self.manifests[AMD64]["mediaType"] = "application/vnd.docker.distribution.manifest.v2+json"
        with self.assertRaises(ValueError):
            self.verify()
        self.assertEqual(self.attestations, [(INDEX, "release.yml", PROVENANCE)])

    def test_any_attestation_failure_aborts_recovery(self):
        for failure_number in range(1, 6):
            with self.subTest(failure_number=failure_number):
                self.attestations.clear()

                def failing_attest(*args):
                    self.attest(*args)
                    if len(self.attestations) == failure_number:
                        raise subprocess.CalledProcessError(1, "gh")

                with self.assertRaises(subprocess.CalledProcessError):
                    self.verify(failing_attest)
                self.assertEqual(len(self.attestations), failure_number)

    @patch("recover_release.subprocess.run")
    def test_cli_attestation_constraints(self, run):
        verify_attestation(IMAGE, AMD64, VERSION, COMMIT, "release-build.yml", CYCLONEDX)
        run.assert_called_once_with([
            "gh", "attestation", "verify", f"oci://{IMAGE}@{AMD64}",
            "--repo", "jariolaine/oci-strongswan-vpn",
            "--signer-workflow", "jariolaine/oci-strongswan-vpn/.github/workflows/release-build.yml",
            "--source-digest", COMMIT, "--source-ref", "refs/tags/v1.2.3",
            "--predicate-type", CYCLONEDX, "--deny-self-hosted-runners",
        ], check=True)


if __name__ == "__main__":
    unittest.main()
