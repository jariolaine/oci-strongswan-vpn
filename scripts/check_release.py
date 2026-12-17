#!/usr/bin/env python3
"""Read-only, fail-closed release identity and published-image checks."""
import argparse
import json
import re
import subprocess
import sys

DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}")
TAG = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
PLATFORMS = ("amd64", "arm64")


def require_release_context(event, action, prerelease, tag, ref, commit,
                            default_branch, git=subprocess.run):
    """Check trusted event metadata and the full-history checkout before CI."""
    if (event, action, prerelease) != ("release", "published", "false"):
        raise ValueError("Expected a published stable GitHub Release")
    if not TAG.fullmatch(tag):
        raise ValueError("Release tag must be stable vMAJOR.MINOR.PATCH")
    if ref != f"refs/tags/{tag}":
        raise ValueError("Event ref does not match the release tag")
    if not COMMIT.fullmatch(commit):
        raise ValueError("Expected a full lowercase release commit SHA")
    if not default_branch:
        raise ValueError("Missing default branch")
    branch = f"refs/remotes/origin/{default_branch}"
    if git(["git", "check-ref-format", branch], capture_output=True).returncode:
        raise ValueError("Invalid default-branch ref")
    head = git(["git", "rev-parse", "HEAD"], capture_output=True, text=True)
    if head.returncode or head.stdout.strip() != commit:
        raise RuntimeError("Checked-out HEAD does not match the release commit")
    ancestry = git(["git", "merge-base", "--is-ancestor", commit, branch],
                   capture_output=True)
    if ancestry.returncode == 1:
        raise RuntimeError(f"Release commit {commit} is not an ancestor of {branch}")
    if ancestry.returncode != 0:
        raise RuntimeError(f"Could not verify release ancestry against {branch}; check full-history checkout")
    print(f"Release tag {tag} matches {commit} in {branch}")


def api_pages(endpoint, collection, **query):
    """Read every page using gh; reject incomplete or malformed responses."""
    cmd = ["gh", "api", "--method", "GET", endpoint, "--paginate",
           "-f", "per_page=100"]
    for key, value in query.items():
        cmd.extend(["-f", f"{key}={value}"])
    try:
        remaining = subprocess.run(cmd, check=True, capture_output=True,
                                   text=True).stdout.lstrip()
    except subprocess.CalledProcessError:
        # Never print tokens or response bodies; identify the failed collection.
        raise RuntimeError(f"GitHub Actions API request failed for {collection}") from None
    decoder = json.JSONDecoder()
    entries = []
    seen_page = False
    while remaining:
        page, end = decoder.raw_decode(remaining)
        remaining = remaining[end:].lstrip()
        seen_page = True
        if not isinstance(page, dict) or not isinstance(page.get(collection), list):
            raise RuntimeError(f"Malformed API response for {collection}")
        if any(not isinstance(item, dict) for item in page[collection]):
            raise RuntimeError(f"Malformed API item for {collection}")
        entries.extend(page[collection])
    if not seen_page:
        raise RuntimeError(f"No valid API pages for {collection}")
    return entries


def require_main_ci(repository, commit, default_branch, api=api_pages):
    """Require the latest applicable default-branch ci.yml run and its actual gate."""
    if not REPOSITORY.fullmatch(repository) or not COMMIT.fullmatch(commit) or not default_branch:
        raise ValueError("Invalid repository, commit or default branch")
    runs = api(f"repos/{repository}/actions/workflows/ci.yml/runs",
               "workflow_runs", branch=default_branch, head_sha=commit)
    applicable = [
        run for run in runs
        if run.get("head_sha") == commit
        and run.get("head_branch") == default_branch
        and run.get("event") in {"push", "workflow_dispatch"}
        and isinstance(run.get("head_repository"), dict)
        and isinstance(run["head_repository"].get("full_name"), str)
        and run["head_repository"]["full_name"].lower() == repository.lower()
    ]
    if not applicable:
        raise RuntimeError(f"No default-branch ci.yml run for {commit}")
    # Reruns retain a run ID. Select the newest applicable run and its current
    # attempt, never an older green run or a similarly named unrelated check.
    for run in applicable:
        if (type(run.get("id")) is not int or run["id"] <= 0
                or type(run.get("run_attempt")) is not int or run["run_attempt"] <= 0
                or not isinstance(run.get("created_at"), str)
                or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", run["created_at"])):
            raise RuntimeError("Invalid CI run identity")
    run = max(applicable, key=lambda item: (item["created_at"], item["id"]))
    run_id, attempt = run["id"], run["run_attempt"]
    if run.get("status") != "completed" or run.get("conclusion") != "success":
        raise RuntimeError(
            f"Latest default-branch CI run {run_id} attempt {attempt} "
            f"is {run.get('status')}/{run.get('conclusion')}; require success"
        )
    jobs = api(f"repos/{repository}/actions/runs/{run_id}/attempts/{attempt}/jobs",
               "jobs")
    gates = [job for job in jobs if job.get("name") == "CI required"]
    if len(gates) != 1 or gates[0].get("status") != "completed" or (
            gates[0].get("conclusion") != "success"):
        raise RuntimeError(f"Run {run_id} attempt {attempt} lacks successful CI required")
    print(f"Default-branch CI run {run_id}, attempt {attempt}, passed for {commit}")


def require_platform_manifest(manifest, digest, tested_id):
    """Verify classic (config ID) and containerd (manifest ID) image stores."""
    if not DIGEST.fullmatch(digest) or not DIGEST.fullmatch(tested_id):
        raise ValueError("Invalid manifest digest or tested image ID")
    if not isinstance(manifest, dict):
        raise RuntimeError("Expected a single-platform schema-v2 manifest")
    config = manifest.get("config")
    if (manifest.get("schemaVersion") != 2 or "manifests" in manifest
            or not isinstance(config, dict)
            or not isinstance(manifest.get("layers"), list)
            or not isinstance(config.get("digest"), str)
            or not DIGEST.fullmatch(config["digest"])):
        raise RuntimeError("Expected a single-platform schema-v2 manifest")
    if digest != tested_id and config["digest"] != tested_id:
        raise RuntimeError("Registry manifest does not reference the tested image")
    print(f"Verified tested image {tested_id} at {digest}")


def published_platforms(index):
    """Resolve both Linux child digests from one immutable public index."""
    if (not isinstance(index, dict) or index.get("schemaVersion") != 2
            or not isinstance(index.get("manifests"), list)):
        raise RuntimeError("Expected a schema-v2 published image index")
    result = {}
    for descriptor in index["manifests"]:
        if not isinstance(descriptor, dict) or not isinstance(descriptor.get("platform"), dict):
            raise RuntimeError("Invalid published platform descriptor")
        platform = descriptor["platform"]
        arch = platform.get("architecture")
        if platform.get("os") != "linux" or arch not in PLATFORMS:
            continue
        digest = descriptor.get("digest")
        if arch in result or not isinstance(digest, str) or not DIGEST.fullmatch(digest):
            raise RuntimeError(f"Expected exactly one valid Linux {arch} descriptor")
        result[arch] = digest
    if set(result) != set(PLATFORMS) or result["amd64"] == result["arm64"]:
        raise RuntimeError("Expected distinct Linux AMD64 and ARM64 child digests")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    preflight = commands.add_parser("preflight")
    for option in ("repository", "commit", "default-branch", "event", "action",
                   "prerelease", "tag", "ref"):
        preflight.add_argument(f"--{option}", required=True)
    platform = commands.add_parser("platform-manifest")
    platform.add_argument("--digest", required=True)
    platform.add_argument("--tested-id", required=True)
    commands.add_parser("published-platforms")
    args = parser.parse_args()
    try:
        if args.command == "preflight":
            require_release_context(args.event, args.action, args.prerelease,
                                    args.tag, args.ref, args.commit, args.default_branch)
            require_main_ci(args.repository, args.commit, args.default_branch)
        elif args.command == "platform-manifest":
            require_platform_manifest(json.load(sys.stdin), args.digest, args.tested_id)
        else:
            print(json.dumps(published_platforms(json.load(sys.stdin))))
    except (ValueError, RuntimeError, KeyError, TypeError, OSError) as error:
        parser.exit(1, f"Release/CI gate failed: {error}\n")


if __name__ == "__main__":
    main()
