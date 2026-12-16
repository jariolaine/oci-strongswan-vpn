# StrongSwan OCI Site-to-Site VPN

A Linux/Docker Site-to-Site IPsec gateway for **two OCI tunnels**, managed by
**strongSwan `swanctl`/VICI**, with **BIRD 2 BGP**, **Linux XFRM interfaces** and
optional **dynamic Docker-network TCP SNAT**. Terraform creates the OCI CPE and
IPsec connection and generates Docker Compose's environment file. The Compose
project is `vpn`, with the service named `strongswan`.

## Contents

- [Repository layout](#repository-layout)
- [Getting started](#getting-started)
- [Pre-built containers from GitHub](#pre-built-containers-from-github)
- [Architecture and internals](#architecture-and-internals)
- [Operations and diagnosis](#operations-and-diagnosis)
- [Documentation](#documentation)
- [Contributing](CONTRIBUTING.md)
- [Security](SECURITY.md)
- [Development commands](#development-commands)

## Repository layout

- `Dockerfile` and `docker-compose.yml`: image build and VPN deployment.
- `config/`: StrongSwan and BIRD configuration files and templates.
- `scripts/`: container runtime, verification and release helpers.
- `terraform/`: OCI infrastructure and environment generation.
- `tests/`: CI and smoke checks.
- `docs/`: release and maintenance documentation.
- `.github/`: automation workflows and dependency update configuration.

The build uses the repository root as its context. The runtime paths inside
the container remain unchanged.

## Getting started

This is a VPN gateway for a trusted Linux host, not a fully isolated
application container. It uses host networking and `NET_ADMIN` and
directly modifies host XFRM interfaces, routes and NAT rules.

1. Review the [host and OCI network requirements](docs/deployment.md#vpn-host-requirements).
2. Configure Terraform using [terraform.tfvars.example](terraform/terraform.tfvars.example),
   an existing OCI DRG and your deployment's addresses, BGP settings and
   credentials. Provide PSKs securely; never commit them.
3. Review the Terraform plan, then provision the connection and generate
   `.env` using [the deployment procedure](docs/deployment.md#terraform-and-deployment).
4. Build locally or deploy a verified release, then check both tunnels
   and application connectivity using the [verification guide](docs/verification.md).

Run the following on the intended VPN host only, after Terraform has
generated the required `.env` and you have reviewed the network requirements:

```bash
docker compose build --pull strongswan
docker compose up -d --force-recreate --no-deps strongswan
docker compose logs --tail=120 strongswan
```

Recreating the container briefly interrupts VPN connectivity. Image-only
updates do not require reapplying Terraform. See [deployment and rollback](docs/deployment.md#deploy-a-pre-built-release).

## Pre-built containers from GitHub

Public image: `ghcr.io/jariolaine/oci-strongswan-vpn`.

Supported image platforms: `linux/amd64` and `linux/arm64`.

- [GitHub releases](https://github.com/jariolaine/oci-strongswan-vpn/releases)
- [GHCR package](https://github.com/jariolaine/oci-strongswan-vpn/pkgs/container/oci-strongswan-vpn)

Named release image tags are promoted only by the stable release workflow,
after validating and scanning both native platform candidates. Wait for
the entire workflow to succeed before deploying.
Git tags alone do not trigger publication. CI does not publish on
pull requests or branch pushes. The publisher produces SBOMs and
GitHub build provenance attestations.

For deployment, select the verified multi-platform index digest from
the completed release workflow, not an unverified moving tag. Follow
[pre-built image deployment](docs/deployment.md#deploy-a-pre-built-release)
and [release verification](docs/releasing.md#verification-and-recovery).

## Architecture and internals

Both OCI tunnels use IKEv2 and XFRM interfaces with independent BGP
sessions managed by BIRD 2. Dynamic SNAT can translate selected Docker
workloads' outbound TCP connections to a BGP-advertised host source
address. The default BGP import policy rejects an OCI-learned default
route; this does not protect against every more-specific route.

- [Network topology and IKE/IPsec settings](docs/architecture.md)
- [Runtime configuration, SNAT and BGP safeguards](docs/configuration.md)

## Operations and diagnosis

A healthy Compose service is not equivalent to two established tunnels.
Use the [health checks](docs/health-checks.md) and [verification guide](docs/verification.md)
to check IKE, BGP, OCI live status and application connectivity.
See [logging](docs/logging.md) for safe diagnostic collection.

## Development commands

Use GNU Make from a development checkout:

```bash
make help
make check
make ci
make scan
```

These commands validate code, build a local test image, run an isolated
smoke test and scan for vulnerabilities. They do not start the VPN,
change OCI resources or publish to GHCR. See [testing](docs/testing.md)
for prerequisites and [maintenance](docs/maintenance.md) for routine
dependency and security reviews.

## Documentation

| Guide | Purpose |
| --- | --- |
| [Architecture](docs/architecture.md) | Network topology and protocol design |
| [Configuration](docs/configuration.md) | Terraform inputs, runtime options, SNAT and BGP routing |
| [Deployment](docs/deployment.md) | Host prerequisites, source builds, releases, rollback and teardown |
| [Health checks](docs/health-checks.md) | Container health and limitations |
| [Logging](docs/logging.md) | Log collection, retention and redaction |
| [Verification](docs/verification.md) | Local and OCI live checks and troubleshooting |
| [Testing](docs/testing.md) | Local checks and CI coverage |
| [Maintenance](docs/maintenance.md) | Dependency, security and release maintenance checklist |
| [Releasing](docs/releasing.md) | Publishing, vulnerability policy, attestations and recovery |
| [Contributing](CONTRIBUTING.md) | Branches, pull requests and review expectations |
| [Security policy](SECURITY.md) | Supported releases, private reporting and deployment security |

## Security and repository hygiene

Do not commit `.env`, real `.tfvars`, Terraform state or plans, VPN
pre-shared keys, OCI credentials or unredacted diagnostics. Terraform
state and container environment metadata can contain secrets even when
the application does not print them.

Read the [security policy](SECURITY.md) before deploying or reporting a
suspected vulnerability.

## License

The repository is distributed under the [MIT license](LICENSE).
Preserve third-party license notices when incorporating external code.
