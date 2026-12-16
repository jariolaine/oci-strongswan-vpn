"""Unit tests for release tag promotion; no network or registry writes."""
import pathlib
import sys
import unittest
import urllib.error
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
from promote_release import Registry, promote

IMAGE = "ghcr.io/jariolaine/oci-strongswan-vpn"
DIGEST = "sha256:" + "a" * 64
OTHER = "sha256:" + "b" * 64
COMMIT = "c" * 40


class PromotionTests(unittest.TestCase):
    def setUp(self):
        self.tags = {DIGEST: DIGEST}
        self.writes = []

    def resolve(self, tag):
        return self.tags.get(tag)

    def copy(self, image, digest, tag):
        self.assertEqual(image, IMAGE)
        self.tags[tag] = digest
        self.writes.append(tag)

    def promote(self, latest=False):
        return promote(IMAGE, "1.0.1", COMMIT, DIGEST, latest,
                       self.resolve, self.copy)

    def test_latest_release(self):
        self.assertEqual(self.promote(True),
                         ["1.0.1", "v1.0.1", f"sha-{COMMIT}", "1.0", "1", "latest"])
        self.assertEqual(len(self.writes), 6)
        self.assertTrue(all(v == DIGEST for v in self.tags.values()))

    def test_maintenance_release_leaves_mutable_aliases_alone(self):
        self.tags["latest"] = OTHER
        self.promote()
        self.assertEqual(self.tags["latest"], OTHER)
        self.assertEqual(len(self.writes), 3)

    def test_existing_version_conflict_stops_before_writing(self):
        for tag in ("1.0.1", "v1.0.1", f"sha-{COMMIT}"):
            with self.subTest(tag=tag):
                self.tags[tag] = OTHER
                with self.assertRaisesRegex(RuntimeError, "Refusing to overwrite"):
                    self.promote(True)
                self.assertEqual(self.writes, [])
                del self.tags[tag]

    def test_same_digest_is_idempotent(self):
        self.promote(True)
        self.writes.clear()
        self.promote(True)
        self.assertEqual(self.writes, [])

    def test_partial_promotion_with_same_digest_can_resume(self):
        self.tags["1.0.1"] = DIGEST
        self.tags["v1.0.1"] = DIGEST
        self.promote(True)
        self.assertEqual(self.writes, [f"sha-{COMMIT}", "1.0", "1", "latest"])

    def test_missing_index_stops_before_writing(self):
        self.tags.clear()
        with self.assertRaisesRegex(RuntimeError, "not readable"):
            self.promote(True)
        self.assertEqual(self.writes, [])

    def test_unverified_promotion_fails(self):
        def wrong_copy(_image, _digest, tag):
            self.tags[tag] = OTHER
        with self.assertRaisesRegex(RuntimeError, "did not preserve"):
            promote(IMAGE, "1.0.1", COMMIT, DIGEST, True, self.resolve, wrong_copy)
        self.assertNotIn("latest", self.tags)


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.registry = Registry.__new__(Registry)
        self.registry.repository = IMAGE.removeprefix("ghcr.io/")
        self.registry.token = "not-a-real-token"

    @patch("urllib.request.urlopen")
    def test_resolves_digest(self, mock):
        response = MagicMock()
        response.headers = {"Docker-Content-Digest": DIGEST}
        mock.return_value.__enter__.return_value = response
        self.assertEqual(self.registry.resolve("1.0.1"), DIGEST)

    @patch("urllib.request.urlopen")
    def test_only_404_is_missing(self, mock):
        for status in (401, 403, 429, 500, 503):
            with self.subTest(status=status):
                mock.side_effect = urllib.error.HTTPError("url", status, "error", {}, None)
                with self.assertRaises(urllib.error.HTTPError):
                    self.registry.resolve("1.0.1")
        mock.side_effect = urllib.error.HTTPError("url", 404, "not found", {}, None)
        self.assertIsNone(self.registry.resolve("1.0.1"))

    @patch("urllib.request.urlopen")
    def test_missing_digest_fails_closed(self, mock):
        response = MagicMock()
        response.headers = {}
        mock.return_value.__enter__.return_value = response
        with self.assertRaisesRegex(RuntimeError, "No valid registry digest"):
            self.registry.resolve("1.0.1")


if __name__ == "__main__":
    unittest.main()
