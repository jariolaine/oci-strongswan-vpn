# Contributing

Thank you for helping improve this project. Read the
[security policy](SECURITY.md) before reporting a suspected vulnerability
and the [architecture guide](docs/architecture.md) before changing VPN
routing or process supervision.

## Development workflow

1. Update your local main branch (`git switch main`, followed by
   `git pull --ff-only origin main`). For external contributors, fork the
   repository and work in your fork.
2. Create a focused branch, for example `fix/bgp-validation`,
   `docs/deployment-guide` or `refactor/container-layout`.
3. Make the smallest coherent change and update relevant documentation and
   tests. Use clear commit messages such as `fix: validate XFRM interface IDs`
   or `docs: clarify deployment prerequisites`.
4. Run `make check` and, for runtime changes, `make ci`. See [local testing](docs/testing.md) and [maintenance](docs/maintenance.md). Do not use actual VPN credentials
   or Terraform state for CI or a public pull request.
5. Push your branch and open a PR targeting main. Include the problem,
   the change, how it was validated and any operational/security impact.
   Clearly state which tests were not run.
6. Review Actions results, including the `CI required` aggregate status
   and applicable vulnerability scans, before merging.

Keep one logical change per PR. A structural or documentation-only PR should
not also modify VPN behavior, change the release policy or update unrelated
dependencies. Do not bypass branch protection.

## Review checklist

- [ ] Source changes match the stated goal and preserve unrelated behavior.
- [ ] VPN network changes account for both tunnels, host routing, SNAT,
      cleanup, and a rollback plan.
- [ ] Runtime changes use existing configuration validation and least
      required privileges.
- [ ] README, configuration, deployment or testing documentation is updated
      when a user-facing behavior changes.
- [ ] Relevant local tests and CI checks pass; any missing tests are disclosed.
- [ ] No actual secrets, state, plans, credentials or sensitive diagnostics
      are included in Git, logs, attachments or example files.
- [ ] New GitHub Action references are pinned to full-length commit SHAs.

For dependency updates, review the upstream release notes, change the
minimum necessary pins and keep the provider lock file consistent. Follow
[releasing](docs/releasing.md) for release maintainer responsibilities;
ordinary contributions do not need to publish images or create release tags.

## Reporting ordinary bugs

Use [GitHub Issues](https://github.com/jariolaine/oci-strongswan-vpn/issues)
with the relevant version, architecture, expected behavior, sanitized
diagnostics and minimal steps to reproduce. Describe whether the issue
involves a local build, CI, an OCI configuration or a running VPN.
Security-sensitive reports must follow [SECURITY.md](SECURITY.md).
