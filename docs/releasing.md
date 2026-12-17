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
  once, validate exactly one distinct descriptor for each target Linux
  architecture, and scan both published platform manifests by digest. Missing
  images or invalid descriptors fail the workflow. No GHCR writes.
- `release.yml`: publish stable GitHub Releases only. The tagged commit
  must be on the default branch's history. Preflight requires the exact
  checked-out release commit and the newest applicable default-branch
  `ci.yml` push or manual run for that SHA, with a successful workflow
  conclusion and exactly one successful **CI required** job in its current
  attempt. A pull request check or an older successful run cannot substitute
  for this gate. The preflight uses read-only Actions permissions.
  Reusable `release-build.yml` builds, smoke-tests and
  scans the exact candidate image on each native architecture, then pushes
  and verifies that its registry manifest references the tested image ID.

For a new release, both platform builds must succeed before the final index
is assembled. A retry may reuse a previously attested index after verifying
its OCI metadata and all original attestations (see recovery below).
The OCI index contains exactly the two verified platform digests and
matching OCI annotations. Platform images receive build provenance and CycloneDX SBOM attestations; the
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
   vulnerability scans to succeed on that exact commit.
2. Update the local main branch and confirm the commit includes all intended
   changes, including workflow fixes. Do not tag an old or dirty checkout:

   ```bash
   git switch main
   git pull --ff-only origin main
   git status --short
   git log -1 --oneline
   git rev-parse HEAD origin/main
   ```

   The working tree must be clean and the two commit SHAs must match.
   Check the successful Actions runs for the exact commit before continuing:

   ```bash
   gh run list --workflow ci.yml --branch main --commit "$(git rev-parse HEAD)"
   ```

   The newest applicable push or manual run must be completed and successful,
   including its **CI required** job. If it is missing, queued, in progress,
   cancelled or failed, resolve the problem and wait for a successful run.
   Do not rely on the CI run for the unmerged feature branch.
3. Choose a new, unused semantic version of the form `vMAJOR.MINOR.PATCH`.
   Replace the placeholder below with the intended version. Check that the
   tag has never been used and does not already exist locally or remotely.
   Create and push an annotated Git tag only after these checks:

   ```bash
   RELEASE_TAG=vMAJOR.MINOR.PATCH  # Replace with the new unused version.
   git tag --list "$RELEASE_TAG"
   git ls-remote --tags origin "refs/tags/$RELEASE_TAG"
   ```

   Stop if either check lists the tag, if remote access fails, or if the
   version was previously used. When ready:

   ```bash
   git tag -a "$RELEASE_TAG" -m "Release $RELEASE_TAG"
   git rev-parse "$RELEASE_TAG^{commit}"
   git push origin "$RELEASE_TAG"
   ```

   Verify that the tagged commit is the same one that passed CI. GitHub
   release workflows use the tagged source revision. Fixes merged later
   will not change a rerun of an existing release.
4. In GitHub, create a Release using that existing tag, write release notes,
   and publish it as a stable release (not a draft or prerelease). Mark it as
   latest if it should update the moving image aliases. A tag push alone
   does not publish an image.
5. Wait for **Publish container image** to succeed. Its run summary gives
   the final immutable image reference. A GitHub Release can be visible
   before its image is ready. Publish only one release at a time: the
   concurrency group serializes active publishing, but a newer queued run
   can replace a pending run.

## OCI image metadata

The Dockerfile defines the same metadata for all builds: title,
description, source, URL, MIT license, version and revision. Development
images default to version `dev` and revision `unknown`. The release build
passes the validated version without a leading `v` and the full source
commit through non-secret build arguments. It verifies all labels on
the actual local candidate before testing and records them in
`release-reports/image-labels.json`.

Each release pushes the exact tested image and verifies its registry
manifest has OCI media types and the expected tested image identity.
The release workflow assembles the final index from the two verified
platform digests with matching annotations, then checks the immutable
index by digest. Index verification requires schema version 2, OCI media
types, exactly two distinct Linux AMD64/ARM64 descriptors and the complete
metadata contract. Only then is the index attested and promoted to
release aliases. The promotion script preserves the verified digest.

Release builds require Buildx and a Docker image store that retains OCI
media types through loading and pushing the image. An incompatible
store fails closed; do not remove the media-type or digest checks.

## Image policy

| Tag | Policy |
| --- | --- |
| `MAJOR.MINOR.PATCH`, `vMAJOR.MINOR.PATCH` | Fixed version aliases |
| `sha-<full commit SHA>` | Fixed commit alias |
| `MAJOR.MINOR`, `MAJOR`, `latest` | Moving aliases; only updated for GitHub's latest stable release |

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
assembled index. After successful index attestation, the publisher records
the exact same digest under `verified-index-vMAJOR.MINOR.PATCH` before
writing any fixed or moving release aliases. This version-specific
checkpoint must never be replaced with a different digest. It is not a
deployment tag. Both candidate and checkpoint tags may be publicly visible
and are retained, not automatically deleted. Review retention manually
without deleting a manifest still referenced by a released index, an
alias, a checkpoint needed for recovery, or an active deployment.

## Vulnerability policy

Trivy scans the local image and generates a CycloneDX SBOM, a JSON report
of all detected vulnerability severities, and a table of fixable HIGH and
CRITICAL vulnerabilities. The latter blocks the release if any are found.
Unfixed vulnerabilities remain in the full report. All three reports use
a fresh private vulnerability database cache, reused only within the scan.
The scanner records and rechecks the local image ID, rejects stale report
files, and validates report presence and JSON structure. Release scans
also confirm the recorded ID matches the tested candidate. Each scan job
summarizes its result and retains available reports even when it fails.
Scanner errors, changed image identity, malformed or missing reports also
fail the job; do not lower severity or disable the gate to bypass a
failure. Review the uploaded reports, update the base image or affected
packages (or remove a demonstrably unused component), review the results,
and rerun CI. Do not add blanket vulnerability exclusions. See
[testing](testing.md#local-vulnerability-scan) and [SECURITY.md](../SECURITY.md).
Security scanning does not replace a live VPN test.

## Verification and recovery

Inspect the release index and check that both target platforms are present
(replace `vMAJOR.MINOR.PATCH` with the actual successful release tag):

```bash
docker buildx imagetools inspect ghcr.io/jariolaine/oci-strongswan-vpn:vMAJOR.MINOR.PATCH
```

For releases produced with the OCI metadata workflow (not older images),
inspect the annotations and platform descriptors directly:

```bash
docker buildx imagetools inspect --raw ghcr.io/jariolaine/oci-strongswan-vpn:vMAJOR.MINOR.PATCH | \
  jq '{mediaType, annotations, manifests}'
```

Verify GitHub build provenance with a recent GitHub CLI, replacing
`sha256:...` with the full reported index digest:

```bash
gh attestation verify oci://ghcr.io/jariolaine/oci-strongswan-vpn@sha256:... \
  --repo jariolaine/oci-strongswan-vpn
```

Compare the version aliases and (if marked latest) the moving aliases
using `docker buildx imagetools inspect`. They should all resolve to the
verified index digest for that release. A non-latest release deliberately
does not update moving aliases.

Deploy using that digest as `VPN_IMAGE` rather than a moving tag. The
scheduled security scans cover the currently published latest image, not
every historical release.

### Recovering an interrupted release

For releases using the recovery workflow, preflight checks the fixed
version/commit aliases and the verified-index checkpoint. The publish
job checks them again, even if preflight was not rerun. If any of these
references exist, all existing references must resolve to one identical
digest. Conflicts, invalid references, non-404 registry errors and missing
manifests fail closed. No moving alias or unverified candidate tag is
trusted as a recovery source.

1. Inspect the failed release run and correct transient registry or
   permission problems. Do not delete fixed tags or the checkpoint.
2. Use **Re-run failed jobs** on the same release workflow run. If needed,
   use **Re-run all jobs**; a successful preflight with a recoverable
   digest skips the native rebuilds. If no checkpoint or fixed alias has
   been recorded yet, the usual native build/test/scan path still applies.
3. Before any recovery promotion, the publisher verifies the existing
   index's exact OCI metadata (including version and commit), the two OCI
   platform manifests, index provenance from `release.yml`, and provenance
   and CycloneDX SBOM attestations for each platform from
   `release-build.yml`. GitHub CLI verification requires the expected
   repository, source commit, release tag ref and signer workflow on
   GitHub-hosted runners. Missing or invalid attestations fail the job.
4. The publisher records or confirms the checkpoint and resumes promotion
   of that same verified digest. Existing fixed aliases are never
   overwritten with different content. Moving aliases are updated only
   if GitHub still identifies this release as latest.
5. Check the successful job summary and confirm that all applicable
   aliases resolve to the original digest.

This recovery path does not rescan or rebuild the already tested and
attested artifacts. It does not claim that their vulnerability scan is
still current. Review current security findings before deployment; if
the image must change, create a new release from a corrected main commit.
Neither this retry path nor a GitHub Release edit changes the original
source or workflow revision. Do not use a previous release to test a new
workflow.

If fixed aliases disagree or recovery verification fails, investigate
the evidence rather than weakening verification or removing the fixed-tag
guard. If a new artifact is needed, use a new version and source commit.
For releases that predate this recovery workflow, inspect the original
run logs and digests before taking any action; they cannot acquire the
new recovery behavior by rerunning.

If a workflow bug is found after publication of a GitHub Release, merge
the fix, verify CI on the corrected main commit and create a new unused
release tag. Do not retag an earlier published version or assume rerunning
a previous release will use the corrected workflow.

For documentation and structural changes, you can defer publication
until a new stable image is needed; merging a PR does not publish to GHCR.
