# Testing

The [CI workflow](../.github/workflows/ci.yml) runs workflow linting,
shell syntax and ShellCheck, Compose interpolation, release-policy,
release-promotion, security-scanner, repository and development-command
unit tests, synthetic build-context verification, Terraform formatting
and validation, native AMD64 and ARM64
container builds, and isolated smoke tests. The aggregate **CI required**
check must succeed before merging to main.

The [security workflow](../.github/workflows/security.yml) runs separate
image vulnerability reports. The reusable release workflow repeats
native build/smoke tests and checks vulnerability policy on the images
that will actually be published.

## Local development commands

Run from the repository root in a clean development checkout without real
deployment credentials. Install GNU Make, Bash, Docker Engine with Compose
v2 and Buildx, Actionlint, ShellCheck, Python 3 and Terraform. CI currently
uses Terraform 1.17.3. On Ubuntu, Make can be installed with
`sudo apt-get install make`.

`make` or `make help` lists available commands; it never starts a VPN.

| Command | Purpose |
| --- | --- |
| `make lint` | Actionlint, shell syntax and ShellCheck |
| `make test` | Synthetic Compose configuration and Python unit tests |
| `make test-context` | Verify Docker context allowlist with a disposable scratch build |
| `make terraform-check` | Format, initialize locked providers, and validate an isolated Terraform copy |
| `make check` | All lint, test and Terraform checks; no image build |
| `make build` | Native local development image build |
| `make smoke` | Build, then run isolated container smoke test |
| `make scan` | Build, smoke-test and vulnerability-scan the image |
| `make ci` | Normal CI checks and smoke test on the local architecture |

For a typical change:

```bash
make check
make ci
```

`make ci` includes `make check`, so the first command is useful for a
quick validation before building; running both is not required.

Run specific checks if troubleshooting:

```bash
make lint-shell-syntax
make lint-shellcheck
make test-compose
make test-unit
```

The Compose test supplies synthetic values and uses `config --quiet`;
it does not read the generated deployment `.env` or start the VPN.
Python unit tests exercise release preflight (including Git ancestry in a
temporary repository), workflow-run identity, published platform descriptors,
scanner failures, the installer, tag promotion, release recovery (including
interrupted promotion, conflicting aliases and attestation constraints),
OCI labels and annotations,
explicit runtime COPY paths, ignore rules and development commands.
They use local test fixtures and mocks; they do not start real Docker
containers or access GitHub, GHCR or OCI. CI
invokes the same Make targets directly so the checks cannot drift apart.
The workflow downloads a pinned, checksum-verified Actionlint binary;
locally install a trusted compatible Actionlint version (CI uses 1.7.12).

### Terraform validation

```bash
make terraform-check
```

The helper copies root Terraform source files and templates plus the
tracked provider lock file to a temporary directory, runs `fmt -check
-diff -recursive`, initializes providers with `-backend=false -input=false
-lockfile=readonly` and runs `validate`. It removes its temporary copy
on exit (including failure). It does not copy real `.tfvars`, state,
plans, `.env` or the existing `.terraform` directory. It overrides
`TF_DATA_DIR` and clears inherited command-specific CLI flags used by
these checks. Provider initialization needs network access or an
appropriately configured local mirror/cache. Do not embed real
credentials in Terraform source files.

Inspect and fix formatting in the actual tracked source files when
a formatting check fails. Do not run recursive formatting with diff
against real secret-bearing input files. Provider/lock updates are a
separate reviewed operation; see [maintenance](maintenance.md#dependency-updates).
Never apply or destroy OCI infrastructure as part of CI.

### Build-context verification

```bash
make test-context
```

This uses a temporary synthetic checkout with the repository's actual
`.dockerignore` and dummy runtime inputs, environment files, private keys,
Terraform state, tooling and reports. A scratch build exports only the
filtered context to a temporary directory, where the test compares its
files with the expected runtime allowlist. It does not read actual
credentials, pull a base image, run a VPN or push an image. The temporary
directory is removed on exit. CI runs this check, and `make ci` includes it.

Keep the Dockerfile's explicit COPY paths, the deny-by-default
`.dockerignore`, and the repository/context regression tests in sync.
An allowlisted runtime file itself must still be free of secrets.

### Native build and smoke test

```bash
make smoke
```

`make build` builds the local `strongswan-oci-vpn:ci` image without pushing.
Specify `PLATFORM=linux/amd64` or `PLATFORM=linux/arm64` if needed; use a
native runner for release-quality validation. The explicit platform
is checked against the locally built image, as are the standard OCI
labels with version `dev` and revision `unknown`. `make smoke` rebuilds before
testing; the lower-level `make smoke-image` is for an image already
built by CI in the same job. Do not run independent builds concurrently
using this same local tag.

The smoke test checks installed commands and scripts, configuration
rendering, BIRD syntax, restricted file permissions and rejection of
missing PSKs. It also checks that the unused Pebble binary is absent.
It does not start charon, create XFRM links, use host networking or
access OCI: the test runs with no network, all capabilities dropped,
and the entrypoint overridden to Bash.

### Local vulnerability scan

```bash
make scan
```

This builds and smoke-tests a fresh local image, installs the same
checksum-verified Trivy binary used in CI, then invokes the existing
scan policy. The temporary report directory is printed before scanning
and retained for inspection (remove it manually when no longer needed).
Use the normal system temporary directory or set `TMPDIR` to a location
outside the repository.

Reports include the local image ID, a CycloneDX SBOM, all-severity
vulnerability JSON, and a blocking fixable HIGH/CRITICAL report. The
scanner uses a fresh database and a private cache for each invocation,
so results can change between runs. It refuses to overwrite an existing
scan report; use a new report directory for an independent scan. See the
[release vulnerability policy](releasing.md#vulnerability-policy).

## Limits of CI

Passing CI does not establish successful IPsec or BGP negotiations,
application reachability, forwarding/firewall correctness, rekeys or
failover. Test live behavior on an authorized, appropriately isolated
or planned deployment using [verification](verification.md).
