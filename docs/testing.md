# Testing

The [CI workflow](../.github/workflows/ci.yml) runs workflow linting,
shell syntax and ShellCheck, Compose interpolation, release-promotion unit
tests, Terraform formatting and validation, native AMD64 and ARM64
container builds, and isolated smoke tests. The aggregate **CI required**
check must succeed before merging to main.

The [security workflow](../.github/workflows/security.yml) runs separate
image vulnerability reports. The reusable release workflow repeats
native build/smoke tests and checks vulnerability policy on the images
that will actually be published.

## Local validation

Run these commands from the repository root with Bash, Docker Engine,
Docker Compose v2 and Buildx, Actionlint, ShellCheck, Python 3 and
Terraform available. CI currently uses Terraform 1.17.3, which honors
the checked-in provider lock file.

Use a clean development checkout without real deployment `.env`,
`.tfvars`, state or credentials. In particular, recursive Terraform
formatting checks can show differences in local secret-bearing files.

```bash
actionlint -color
```

```bash
for script in scripts/*.sh tests/*.sh; do
  bash -n "$script" || break
done

shellcheck -x scripts/*.sh tests/*.sh
bash tests/compose-config.sh
python3 -m unittest discover -s tests -p test_release.py -v
git diff --check
```

The Compose test supplies synthetic values and uses `config --quiet`;
it does not start the VPN. The release-promotion unit tests use mocks
and do not access or modify GHCR.

### Terraform validation

From a clean checkout that does not contain real deployment data:

```bash
terraform -chdir=terraform fmt -check -diff -recursive
terraform -chdir=terraform init -backend=false -input=false -lockfile=readonly
terraform -chdir=terraform validate
```

Provider initialization downloads the locked providers. These checks do
not require applying infrastructure or testing an actual OCI connection.
Do not run `terraform apply` or `terraform destroy` as part of CI.

### Native build and smoke test

Run on a supported Linux architecture:

```bash
docker buildx build --pull --load --file Dockerfile \
  --tag strongswan-oci-vpn:ci .

docker run --rm -i \
  --network none --cap-drop ALL --security-opt no-new-privileges \
  --entrypoint /bin/bash strongswan-oci-vpn:ci -s < tests/container-smoke.sh
```

The test checks installed commands and scripts, configuration rendering,
BIRD configuration syntax, restricted file permissions and rejection
of missing PSKs. It also checks that the unused Pebble binary is absent. It does not start charon, create XFRM links, use host
networking or access OCI. CI runs this on native AMD64 and ARM64 runners.

### Local vulnerability scan

After the native build, use the same checksum-verified Trivy installer
and scan script as CI. Keep reports outside the repository:

```bash
SCAN_DIR=$(mktemp -d)
bash scripts/install-trivy.sh "$SCAN_DIR/bin"
bash scripts/scan-container.sh "$SCAN_DIR/bin/trivy" \
  strongswan-oci-vpn:ci "$SCAN_DIR/reports"
```

This produces a CycloneDX SBOM, all-severity vulnerability report and
a blocking fixable HIGH/CRITICAL report. The scanner uses an updated
vulnerability database, so results can change between runs. See
[release vulnerability policy](releasing.md#vulnerability-policy).

## Limits of CI

Passing CI does not establish successful IPsec or BGP negotiations,
application reachability, forwarding/firewall correctness, rekeys or
failover. Test live behavior on an authorized, appropriately isolated
or planned deployment using [verification](verification.md).
