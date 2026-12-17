# Maintenance

This checklist is for repository maintainers. Make targets are development
checks, not production actions. For deployment or rollback, follow
[deployment](deployment.md); for security reports, follow the
[security policy](../SECURITY.md).

## Regular review

| When | Review |
| --- | --- |
| Each PR | CI required, applicable security scans, focused diff, tests and documentation |
| Weekly | Dependabot PRs, scheduled security reports, GitHub advisories and upstream dependency notices |
| Before a release | Current main commit, successful CI and security runs, new version tag, image digests and attestations |
| Periodically | Access permissions, branch/tag protections, obsolete candidate/checkpoint tags, documentation links, host updates and recovery readiness |
| On a security finding | Affected packages/versions, fix availability, exposure, update and verification |

Do not merge dependency PRs or promote release artifacts solely because an
automated report is green. Review the change and its impact on Ubuntu,
strongSwan, BIRD, OCI provider behavior and both platform architectures.

## Dependency updates

| Component | Update process |
| --- | --- |
| GitHub Actions | Review Dependabot PRs, upstream release notes and full SHA pins |
| Ubuntu base image/OS packages | Review refreshed native-image scans; rebuild and test both architectures |
| Terraform providers | Review upstream release notes, update lock file in an isolated development checkout without a backend, review lock diff and validate |
| Terraform CLI | Deliberately change the CI version pin and document the new tested version |
| Actionlint | Review upstream releases; update the version, archive name/URL and checksum in the CI workflow together |
| Trivy | Review upstream release and checksum-file digest; update both pinned values in [install-trivy.sh](../scripts/install-trivy.sh) |

Dependabot does not update manually downloaded Actionlint or Trivy
binaries. Never remove checksum verification or replace commit SHA pins
with moving tags to simplify an update.

Terraform lock-file changes are separate from routine validation. Review
provider selection and lock-file checksums, and preserve support for the
platforms on which Terraform is run. Do not initialize a real backend or
run a deployment just to refresh a provider lock.

Validate changes with [development commands](testing.md#local-development-commands).
Submit small PRs for dependency or tooling changes, and do not weaken the
existing Trivy gate to make a run pass.

## Security reporting and remediation

- Review scheduled scan results for both rebuilt and currently published
  latest platform images. Job summaries identify scan outcomes and local
  image IDs; published-image reports also record index and platform
  digests. Reports are kept as Actions artifacts for 30 days. Scheduled
  scans do not cover every historical version.
- Inspect blocking or new findings in the uploaded vulnerability reports.
  Update affected packages or base images, or remove verified unused
  components; document the reasoning and re-run both platform checks.
- Review private vulnerability reports and coordinate fixes. Do not put
  real deployment details or secret values in GitHub Issues or logs.
- Review GitHub repository access, allowed pinned actions, required status
  checks, private reporting, and package write access. Keep administrative
  and package permissions limited to trusted maintainers.

## Release and registry maintenance

1. Merge all intentional changes and verify the exact main commit passed
   CI and applicable security checks. Require the latest applicable main
   push/manual CI run and its actual **CI required** job, not a feature
   branch or pull request check.
2. Follow the [release procedure](releasing.md#release-procedure) using a
   new unused tag, publish the GitHub Release, and wait for successful
   image promotion and attestations.
3. Inspect the released index, OCI annotations and platform descriptors,
   and verify its build provenance. Record the immutable index digest
   for deployment and rollback.
4. Review retained candidate and verified-index checkpoint tags manually.
   Preserve checkpoints for incomplete releases and avoid deleting a
   manifest still referenced by a released index, alias, or active
   deployment. Recover only the original attested digest using the
   [recovery procedure](releasing.md#recovering-an-interrupted-release).
   Never overwrite a fixed release tag to repair a failed workflow.

There is no automatic registry cleanup, release creation, deployment, or
Terraform apply/destroy Make target. Keep production credentials and
recovery information outside Git, and verify live connectivity after
image changes using [verification](verification.md).

## Build context and metadata

- Keep runtime COPY paths and the default-deny `.dockerignore` in sync.
  Review additional allowed files carefully; do not allow whole source
  directories. Run `make test-context` after changing the build context.
- Keep local keys, environment files, Terraform state/inputs and disposable
  reports untracked. Commit sanitized examples and the provider lock file.
  Ignore rules are not a substitute for checking staged changes for secrets:
  already tracked files remain tracked even if an ignore rule matches.
- Update the Dockerfile's OCI label contract and
  `scripts/image_metadata.py` together if project metadata changes.
  The final release index must be annotated and verified before attestation,
  not modified after its digest has been attested.

## Standard command vocabulary

For other container repositories, use the same local command names where
applicable: make lint, test, check, build, smoke, scan and ci. Adapt each
target to that repository's own tests. Terraform validation is specific
to projects with Terraform and should not be required by unrelated
projects. This project intentionally leaves application-specific release
and deployment procedures separate.
