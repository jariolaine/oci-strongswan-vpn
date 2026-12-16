# Security policy

## Supported releases

The project recommends the newest **successfully published stable release**
and its verified GHCR image digest. Security scanning and remediation focus
on the current development branch and the currently published latest image.
Older releases are not routinely rescanned or maintained as separate
support branches; upgrade to a successful current release where possible.
A failed publication, draft, prerelease or `candidate-*` image is not a
supported production release.

Check [releases](https://github.com/jariolaine/oci-strongswan-vpn/releases)
and [release verification](docs/releasing.md#verification-and-recovery)
before updating. A passing scanner does not guarantee that an image is
free of vulnerabilities.

## Reporting a vulnerability

Please report suspected security vulnerabilities privately through the
repository's [GitHub security advisories](https://github.com/jariolaine/oci-strongswan-vpn/security/advisories)
page. Select **Report a vulnerability** if available.

If private reporting is not available, do not post the details publicly.
Open a non-sensitive issue requesting a private reporting channel, without
including reproduction steps, affected deployments or secret material.
Ordinary bugs and questions can be reported through
[GitHub Issues](https://github.com/jariolaine/oci-strongswan-vpn/issues).

Include, when relevant:

- The affected release or commit SHA, exact image digest and architecture.
- The affected component, CVE identifier if known, and expected versus actual
  behavior.
- Minimal, sanitized reproduction details from a system you are authorized
  to test, and the potential impact.
- A proposed mitigation or fix, if known.

Never send real PSKs, OCI credentials, private keys, access tokens, Terraform
state or unredacted logs/configuration, even in a private report. Use
synthetic credentials and documentation/example addresses instead.

Please coordinate disclosure with the maintainer to allow time for review
and remediation. This is a maintainer-run project; no fixed response or
resolution time is promised. For vulnerabilities in an upstream dependency,
also follow that dependency's security reporting policy when appropriate.

## Deployment security and trust boundary

The container intentionally uses Linux host networking and `NET_ADMIN`
to configure IPsec/XFRM, BGP routes and NAT in the host network namespace.
It is not a security boundary between mutually untrusted workloads. Deploy
it only on a trusted host with restricted Docker and administrative access.
Do not add `privileged: true`, unnecessary capabilities or Docker socket
mounts. Retain the existing no-new-privileges setting.

The container does not implement a host firewall policy or OCI network
security rules. Restrict administrative access and allow only the network
traffic needed for your deployment. Review BGP import/export policy,
underlay routes and return paths; accepting a default route or a more-specific
route covering an IKE endpoint can disrupt connectivity. See
[deployment prerequisites](docs/deployment.md#vpn-host-requirements) and
[BGP safeguards](docs/configuration.md#bgp-routing-safeguards).

## Secrets and sensitive data

- Never commit actual `.env`, real `.tfvars`, state or plan files, backups
  containing secrets, OCI credentials, or PSKs. Commit the Terraform
  provider lock file, not Terraform's working directory.
- Terraform's `sensitive` flag limits display, not storage: local state and
  saved plans can contain sensitive values. Restrict, protect and back up
  state and plans as secrets. See [Terraform's sensitive data guidance](https://developer.hashicorp.com/terraform/language/manage-sensitive-data).
- Generated `.env` and runtime configuration are written mode 0600; restrict
  access to them and to container metadata, which can still contain PSKs.
  Base64-encoded PSKs in `swanctl.conf` are not encrypted.
- Avoid putting secrets into shell history, command arguments, screenshots,
  issue reports, builds, Actions logs or artifacts. Do not send unredacted
  `docker compose config`, `docker inspect`, `terraform show`, or XFRM state
  dumps. Use `ip xfrm state list nokeys` for state diagnostics, and still
  sanitize topology and identifiers. See [logging](docs/logging.md).
- If real credentials are exposed, revoke or rotate the affected credentials
  and coordinate replacement PSKs on both VPN endpoints. Treat published
  secrets as compromised even if a Git commit or artifact is later deleted.

## Software supply chain

- Review changes through pull requests and require the aggregate
  `CI required` status check before merging to the default branch.
- GitHub Actions use full-length SHA pins and restricted token permissions;
  publishing is restricted to stable releases and trusted maintainers.
- Trivy scans both platform candidates. Fixable HIGH/CRITICAL findings and
  scanner failures block the release. All severities are reported, including
  unfixed findings. Security scanning cannot establish exploitability or
  replace a security review.
- Release images are accompanied by build provenance attestations and
  per-platform CycloneDX SBOM attestations. Verify the image digest and
  provenance before deploying; tags can be changed by external registry
  writers.
- Review advisories and Dependabot updates promptly. Follow the
  [release policy](docs/releasing.md) for fixes, verification and recovering
  from failed publication. Do not bypass scans or overwrite release tags to
  make an unsuccessful run pass.
