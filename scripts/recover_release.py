#!/usr/bin/env python3
"""Resume release publication only from a coherent, attested OCI index."""
import argparse
import json
import subprocess

from check_release import published_platforms
from image_metadata import metadata, verify_index, verify_platform
from promote_release import COMMIT, DIGEST, IMAGE, VERSION, Registry, copy_index

PROVENANCE = "https://slsa.dev/provenance/v1"
CYCLONEDX = "https://cyclonedx.org/bom"


def references(version, commit):
    if not VERSION.fullmatch(version) or not COMMIT.fullmatch(commit):
        raise ValueError("Invalid release version or commit")
    # Include the commit alias: one source commit cannot publish two versions.
    return (version, f"v{version}", f"sha-{commit}", f"verified-index-v{version}")


def discover(version, commit, resolve):
    """Only absence of every reference permits a fresh release build."""
    found = {}
    for tag in references(version, commit):
        digest = resolve(tag)
        if digest is not None:
            if not DIGEST.fullmatch(digest):
                raise RuntimeError(f"Invalid digest for {tag}")
            found[tag] = digest
    if len(set(found.values())) > 1:
        details = ", ".join(f"{tag}={digest}" for tag, digest in found.items())
        raise RuntimeError(f"Conflicting release references; refusing recovery: {details}")
    digest = next(iter(found.values()), None)
    if digest is not None and resolve(digest) != digest:
        raise RuntimeError("Existing release index is not readable by digest")
    return digest


def inspect_manifest(image, digest):
    return json.loads(subprocess.check_output(
        ["docker", "buildx", "imagetools", "inspect", "--raw", f"{image}@{digest}"],
        text=True,
    ))


def verify_attestation(image, digest, version, commit, workflow, predicate):
    repository = image.removeprefix("ghcr.io/")
    subprocess.run([
        "gh", "attestation", "verify", f"oci://{image}@{digest}",
        "--repo", repository,
        "--signer-workflow", f"{repository}/.github/workflows/{workflow}",
        "--source-digest", commit,
        "--source-ref", f"refs/tags/v{version}",
        "--predicate-type", predicate,
        "--deny-self-hosted-runners",
    ], check=True)


def verify_recovery(image, version, commit, digest, inspect, attest):
    """Check the exact recovered artifact, not newly rebuilt platform images."""
    if not IMAGE.fullmatch(image) or not DIGEST.fullmatch(digest):
        raise ValueError("Invalid image or index digest")
    expected = metadata(f"https://github.com/{image.removeprefix('ghcr.io/')}",
                        version, commit, release=True)
    index = inspect(image, digest)
    platforms = published_platforms(index)
    verify_index(index, platforms["amd64"], platforms["arm64"], expected)
    # The original index must have been attested by the release publisher.
    attest(image, digest, version, commit, "release.yml", PROVENANCE)
    # Each child must be an OCI image with both original attestations from
    # the native build workflow, where smoke tests and Trivy gate publication.
    for arch in ("amd64", "arm64"):
        child = platforms[arch]
        verify_platform(inspect(image, child))
        attest(image, child, version, commit, "release-build.yml", PROVENANCE)
        attest(image, child, version, commit, "release-build.yml", CYCLONEDX)


def checkpoint(image, version, commit, digest, resolve, copy):
    """Record an already verified index before writing any release aliases."""
    if not IMAGE.fullmatch(image) or not DIGEST.fullmatch(digest):
        raise ValueError("Invalid image or index digest")
    previous = discover(version, commit, resolve)
    if previous is not None and previous != digest:
        raise RuntimeError(f"Refusing to replace existing release index {previous}")
    if resolve(digest) != digest:
        raise RuntimeError("Verified candidate index is not readable by digest")
    tag = references(version, commit)[-1]
    existing = resolve(tag)
    if existing is not None and existing != digest:
        raise RuntimeError(f"Refusing to overwrite checkpoint {tag}")
    if existing is None:
        copy(image, digest, tag)
    if resolve(tag) != digest:
        raise RuntimeError("Checkpoint did not preserve the verified digest")
    # Recheck fixed references after writing the checkpoint.
    if discover(version, commit, resolve) != digest:
        raise RuntimeError("Release references changed while recording checkpoint")
    print(f"{image}:{tag} -> {digest}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("discover", "verify", "checkpoint"):
        command = commands.add_parser(name)
        for option in ("image", "version", "commit"):
            command.add_argument(f"--{option}", required=True)
        if name != "discover":
            command.add_argument("--digest", required=True)
    args = parser.parse_args()
    if not IMAGE.fullmatch(args.image):
        parser.error("Expected a fully qualified GHCR image name")
    try:
        references(args.version, args.commit)
        if args.command == "verify":
            verify_recovery(args.image, args.version, args.commit, args.digest,
                            inspect_manifest, verify_attestation)
        else:
            registry = Registry(args.image)
            if args.command == "discover":
                print(discover(args.version, args.commit, registry.resolve) or "")
            else:
                checkpoint(args.image, args.version, args.commit, args.digest,
                           registry.resolve, copy_index)
    except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Release recovery failed: {error}\n")


if __name__ == "__main__":
    main()
