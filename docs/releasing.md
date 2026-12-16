# Releasing

The public container image is `ghcr.io/jariolaine/oci-strongswan-vpn`.
Keep CI, security reporting and publication separate.

## Workflows

- `ci.yml`: validate every branch and pull request. Require the aggregate
  check **CI required** on the default branch. The native AMD64 and ARM64
  builds and smoke tests do not push images.
- `security.yml`: scan refreshed native images on main, relevant pull
  requests, manual runs and a weekly schedule (Monday 04:15 UTC). Scheduled
  and manual runs additionally resolve the existing public `latest` index
  once and scan both published platform manifests by digest. No GHCR writes.
- `release.yml`: publish stable GitHub Releases only. The tagged commit
  must be on the default branch's history and have a successful **CI
  required** check. Reusable `release-build.yml` builds, smoke-tests and
  scans the exact candidate image on each native architecture, then pushes
  and verifies that its registry manifest references the tested image ID.

Both platform builds must succeed before the final index is assembled.
The index contains exactly the two verified platform digests. Platform
images receive build provenance and CycloneDX SBOM attestations; the
multi-platform index receives a build provenance attestation. The reports
are retained as Actions artifacts for 30 days.

The workflows use the repository's built-in token. Only publishing jobs
request package write, OIDC and attestation write permissions. Do not put
real VPN credentials, OCI credentials or Terraform state into CI.
The Trivy binary is installed from a pinned GitHub release with a pinned
checksum file and verified architecture-specific archive. To update Trivy,
review the upstream release and update both the version and checksum-file
digest in `scripts/install-trivy.sh`; Dependabot does not update that script.

## Release procedure

1. Merge reviewed changes to main and wait for **CI required** and the
   vulnerability scans to succeed on that commit.
2. Choose a new, unused semantic version, e.g. `v1.0.1`. From the up-to-date
   main branch, create and push an annotated Git tag:

   ```bash
   git switch main
   git pull --ff-only origin main
   git tag -a v1.0.1 -m "Release v1.0.1"
   git push origin v1.0.1
   ```

3. In GitHub, create a Release using that existing tag, write release notes,
   and publish it as a stable release (not a draft or prerelease). Mark it as
   latest if it should update the moving image aliases. A tag push alone
   does not publish an image.
4. Wait for **Publish container image** to succeed. Its run summary gives
   the final immutable image reference. A GitHub Release can be visible
   before its image is ready. Publish only one release at a time: the
   concurrency group serializes active publishing, but a newer queued run
   can replace a pending run.

## Image policy

| Tag | Policy |
| --- | --- |
| `1.0.1`, `v1.0.1` | Fixed version aliases |
| `sha-<full commit SHA>` | Fixed commit alias |
| `1.0`, `1`, `latest` | Moving aliases; only updated for GitHub's latest stable release |

The promotion script checks all fixed aliases before writing any named
release tags and refuses to replace an existing different digest. Existing
aliases to the same digest are safe to reuse. If a release is not GitHub's
latest release, none of the moving aliases are updated.

This is a workflow policy, not an atomic registry lock. Registry writers
outside this workflow can still replace tags. Restrict release/tag creation
and package write access to trusted maintainers. Avoid reusing a released
Git tag or publishing different versions from the same commit, since a
fixed commit alias cannot point to two different digests.

Temporary `candidate-*` tags identify the tested platform images and the
assembled index. They may be publicly visible and are not deployment tags.
They are retained, not automatically deleted. Review retention manually
without deleting a manifest still referenced by a released index or alias.

## Vulnerability policy

Trivy scans the local image and generates a CycloneDX SBOM, a JSON report
of all detected vulnerability severities, and a table of fixable HIGH and
CRITICAL vulnerabilities. The latter blocks the release if any are found.
Unfixed vulnerabilities remain in the full report. Scanner errors also
fail the job; do not lower severity or disable the gate to bypass a
failure. Update the base image or affected packages, review the results,
and rerun CI. Security scanning does not replace a live VPN test.

## Verification and recovery

Inspect the release index and check that both target platforms are present:

```bash
docker buildx imagetools inspect ghcr.io/jariolaine/oci-strongswan-vpn:v1.0.1
```

Verify GitHub build provenance with a recent GitHub CLI, replacing
`sha256:...` with the full reported index digest:

```bash
gh attestation verify oci://ghcr.io/jariolaine/oci-strongswan-vpn@sha256:... \
  --repo jariolaine/oci-strongswan-vpn
```

Deploy using that digest as `VPN_IMAGE` rather than a moving tag. The
scheduled security scans cover the currently published latest image, not
every historical release.

If publication fails after some aliases have been created, inspect the
existing digests and run logs. Rerun only failed jobs when the successful
candidate builds and their outputs are still available. A complete rebuild
may produce a different digest; the fixed-tag guard will refuse to replace
the earlier image. Never delete or overwrite an existing version tag just
to make a rerun pass. Resolve the cause and use a new version if a new
artifact is needed.
