#!/usr/bin/env python3
"""Promote an already verified GHCR index without replacing version tags."""
import argparse
import json
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request

DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
COMMIT = re.compile(r"[0-9a-f]{40}")
IMAGE = re.compile(r"ghcr\.io/[a-z0-9][a-z0-9_.-]*/[a-z0-9][a-z0-9_.-]*")
ACCEPT = ", ".join((
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
))


class Registry:
    """Read public GHCR manifests; only HTTP 404 means a missing reference."""

    def __init__(self, image):
        self.repository = image.removeprefix("ghcr.io/")
        params = urllib.parse.urlencode({
            "service": "ghcr.io",
            "scope": f"repository:{self.repository}:pull",
        })
        with urllib.request.urlopen(f"https://ghcr.io/token?{params}", timeout=30) as response:
            result = json.load(response)
        self.token = result.get("token") or result.get("access_token")
        if not isinstance(self.token, str) or not self.token:
            raise RuntimeError("GHCR did not return a pull token")

    def resolve(self, reference):
        url = f"https://ghcr.io/v2/{self.repository}/manifests/{reference}"
        request = urllib.request.Request(
            url, method="HEAD",
            headers={"Authorization": f"Bearer {self.token}", "Accept": ACCEPT},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                digest = response.headers.get("Docker-Content-Digest", "")
                if not DIGEST.fullmatch(digest):
                    raise RuntimeError(f"No valid registry digest returned for {reference}")
                return digest
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            # Authentication, rate-limit and server failures must not be
            # interpreted as missing tags.
            raise


def copy_index(image, digest, tag):
    subprocess.run(
        ["docker", "buildx", "imagetools", "create",
         "--tag", f"{image}:{tag}", f"{image}@{digest}"],
        check=True,
    )


def promote(image, version, commit, digest, latest, resolve, copy):
    if not (IMAGE.fullmatch(image) and VERSION.fullmatch(version)
            and COMMIT.fullmatch(commit) and DIGEST.fullmatch(digest)):
        raise ValueError("Invalid image name, version, commit or digest")
    if resolve(digest) != digest:
        raise RuntimeError("Verified candidate index is not readable by digest")

    fixed = [version, f"v{version}", f"sha-{commit}"]
    # Check every fixed alias before publishing any named release tag.
    for tag in fixed:
        existing = resolve(tag)
        if existing is not None and existing != digest:
            raise RuntimeError(f"Refusing to overwrite {image}:{tag} ({existing})")

    major, minor, _ = version.split(".")
    aliases = [f"{major}.{minor}", major, "latest"] if latest else []
    for tag in fixed + aliases:
        existing = resolve(tag)
        if tag in fixed and existing is not None and existing != digest:
            raise RuntimeError(f"Refusing to overwrite {image}:{tag} ({existing})")
        if existing != digest:
            copy(image, digest, tag)
        if resolve(tag) != digest:
            raise RuntimeError(f"Promotion did not preserve the digest: {tag}")
        print(f"{image}:{tag} -> {digest}")
    return fixed + aliases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--digest", required=True)
    parser.add_argument("--latest", action="store_true")
    args = parser.parse_args()
    if not IMAGE.fullmatch(args.image):
        parser.error("Expected a fully qualified GHCR image name")
    registry = Registry(args.image)
    promote(args.image, args.version, args.commit, args.digest, args.latest,
            registry.resolve, copy_index)


if __name__ == "__main__":
    main()
