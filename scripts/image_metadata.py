#!/usr/bin/env python3
"""Generate and validate the metadata of StrongSwan OCI VPN images and release indexes."""
import argparse
import json
import re
import sys

PREFIX = "org.opencontainers.image."
SOURCE = "https://github.com/jariolaine/oci-strongswan-vpn"
TITLE = "StrongSwan OCI VPN"
DESCRIPTION = "Dual-tunnel OCI IPsec VPN gateway with BIRD BGP and XFRM"
OCI_INDEX = "application/vnd.oci.image.index.v1+json"
OCI_MANIFEST = "application/vnd.oci.image.manifest.v1+json"
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
REVISION = re.compile(r"[0-9a-f]{40}")
VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
REPOSITORY = re.compile(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


def metadata(source, version, revision, *, release=False):
    """Use one expected metadata map for platform labels and index annotations."""
    if not REPOSITORY.fullmatch(source):
        raise ValueError("Expected an HTTPS GitHub repository URL")
    if version == "dev" and not release:
        if revision != "unknown" and not REVISION.fullmatch(revision):
            raise ValueError("Development revision must be unknown or a full commit SHA")
    elif not VERSION.fullmatch(version) or not REVISION.fullmatch(revision):
        raise ValueError("Release metadata requires stable X.Y.Z and a full commit SHA")
    return {PREFIX + key: value for key, value in {
        "title": TITLE,
        "description": DESCRIPTION,
        "source": source,
        "url": source,
        "licenses": "MIT",
        "version": version,
        "revision": revision,
    }.items()}


def verify_metadata(actual, expected):
    if not isinstance(actual, dict):
        raise ValueError("Expected a metadata object")
    for key, value in expected.items():
        if actual.get(key) != value:
            raise ValueError(f"Missing or mismatched OCI metadata: {key}")


def verify_platform(manifest):
    """Require OCI media types so Buildx can create an annotated OCI index."""
    if not isinstance(manifest, dict) or manifest.get("schemaVersion") != 2 or (
        manifest.get("mediaType") != OCI_MANIFEST or "manifests" in manifest
        or not isinstance(manifest.get("config"), dict)
        or not isinstance(manifest.get("layers"), list)
    ):
        raise ValueError(
            "Expected an OCI platform manifest; check the OCI exporter and Docker image store"
        )


def verify_index(index, amd64, arm64, expected):
    if not DIGEST.fullmatch(amd64) or not DIGEST.fullmatch(arm64) or amd64 == arm64:
        raise ValueError("Expected two distinct validated platform digests")
    if not isinstance(index, dict) or index.get("schemaVersion") != 2 or index.get("mediaType") != OCI_INDEX:
        raise ValueError("Expected a schema-v2 OCI image index, not a Docker manifest list")
    manifests = index.get("manifests")
    if not isinstance(manifests, list) or len(manifests) != 2:
        raise ValueError("Index must contain exactly two platform descriptors")
    required = {"amd64": amd64, "arm64": arm64}
    for descriptor in manifests:
        if not isinstance(descriptor, dict):
            raise ValueError("Malformed platform descriptor")
        platform = descriptor.get("platform")
        if not isinstance(platform, dict) or platform.get("os") != "linux":
            raise ValueError("Expected Linux platform descriptor")
        arch = platform.get("architecture")
        size = descriptor.get("size")
        if not isinstance(arch, str) or arch not in required or (
            descriptor.get("digest") != required[arch]
            or descriptor.get("mediaType") != OCI_MANIFEST
            or type(size) is not int or size <= 0
        ):
            raise ValueError("Unexpected platform, manifest media type, size or digest")
        del required[arch]
    if required:
        raise ValueError("Missing required platform descriptor")
    verify_metadata(index.get("annotations"), expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("annotations", "verify-labels", "verify-index"):
        child = commands.add_parser(command)
        child.add_argument("--source", default=SOURCE)
        child.add_argument("--version", required=True)
        child.add_argument("--revision", required=True)
        if command == "verify-index":
            child.add_argument("--amd64", required=True)
            child.add_argument("--arm64", required=True)
    commands.add_parser("verify-platform")
    args = parser.parse_args()
    try:
        if args.command == "verify-platform":
            verify_platform(json.load(sys.stdin))
        else:
            expected = metadata(args.source, args.version, args.revision,
                                release=args.command != "verify-labels")
            if args.command == "annotations":
                for key, value in expected.items():
                    print(f"index:{key}={value}")
            elif args.command == "verify-labels":
                verify_metadata(json.load(sys.stdin), expected)
            else:
                verify_index(json.load(sys.stdin), args.amd64, args.arm64, expected)
    except (ValueError, TypeError) as error:
        parser.exit(1, f"OCI metadata verification failed: {error}\n")


if __name__ == "__main__":
    main()
