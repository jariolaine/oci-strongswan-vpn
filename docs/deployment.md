# Deployment

Run the commands from the repository root on the intended trusted Linux VPN host. Review [configuration](configuration.md) and [security](../SECURITY.md) first. The live deployment commands modify OCI resources or host networking; they are not part of CI.

## VPN host requirements

- **Linux kernel 4.19+** with XFRM-interface support and **`iproute2` 5.1+** (needed for `ip link add ... type xfrm`).
  On modular kernels, `sudo modprobe xfrm_interface` may be required.
- Docker Engine with Linux host networking; `NET_ADMIN` is granted to the
  container. Run only on a trusted host: this grants management of **host**
  networking and firewall state.
- Host IPv4 forwarding: `sudo sysctl -w net.ipv4.ip_forward=1` if routing
  containers. Persist it using your host's sysctl configuration.
- Two reachable OCI VPN public endpoints. Allow UDP **500 and 4500**;
  forced UDP encapsulation makes **4500 mandatory**. Allow TCP **179**
  over both encrypted inside links.
- Non-overlapping host, Docker and OCI CIDRs; allow Docker-to-XFRM forwarding
  and related replies in the host firewall. The SNAT script **does not** add
  FORWARD-chain permissions.
- Source prefixes advertised by BGP must actually exist in BIRD/kernel
  routing, and OCI must have matching return paths in its DRG route tables.
- If Docker uses nftables instead of iptables, review integration and custom
  forwarding rules; the included SNAT script specifically uses `iptables`.

The public OCI tunnel endpoint traffic must continue to use the **host's
underlay**, not a route learned through the VPN. The XFRM setup refuses to
proceed when the endpoint route resolves over an `xfrm-*` or `vti*` interface.

## Terraform and deployment

Install Terraform (the module requires at least 1.2.0; CI tests 1.17.3)
and configure OCI provider authentication with authorized credentials
for the intended tenancy and compartment. Use a shell without command
tracing when entering secrets.

1. Copy `terraform/terraform.tfvars.example` to
   `terraform/terraform.tfvars` and fill in OCI, BGP, CPE and inside-tunnel
   settings. Do not overwrite an existing deployment's inputs or commit
   the `.tfvars` file.
2. Supply the two pre-shared keys using Terraform's native environment
   variables (not in Git):

   ```bash
   read -rsp 'Tunnel 1 PSK: ' TF_VAR_tun_1_shared_secret; printf '\n'
   read -rsp 'Tunnel 2 PSK: ' TF_VAR_tun_2_shared_secret; printf '\n'
   export TF_VAR_tun_1_shared_secret TF_VAR_tun_2_shared_secret
   ```

3. Inspect and apply Terraform:

   ```bash
   terraform -chdir=terraform init
   terraform -chdir=terraform validate
   terraform -chdir=terraform plan
   terraform -chdir=terraform apply
   ```

   The native `templatefile()`/`local_sensitive_file` mechanism writes root
   `.env` (mode `0600`), including the actual OCI public tunnel IP addresses,
   PSKs, BGP settings, XFRM IDs, and SNAT options.

   Review Terraform outputs with:

   ```bash
   terraform -chdir=terraform output
   unset TF_VAR_tun_1_shared_secret TF_VAR_tun_2_shared_secret
   ```

   Outputs include `tun_1_ip` / `tun_2_ip`, the IPSec connection ID,
   tunnel IDs, `tun_1_routing` / `tun_2_routing`, and
   `tun_1_bgp_state` / `tun_2_bgp_state`. These values come from
   Terraform's **last state refresh**; they are **not a live BGP health
   check**. See the [OCI CLI verification helper](verification.md#verify-oci-bgp-status-via-the-live-api).

4. Build and start the container:

   ```bash
   docker compose build --pull --no-cache strongswan
   docker compose up -d --force-recreate --no-deps strongswan
   docker compose logs --tail=120 strongswan
   ```

Changes to the generated `.env` are not loaded into an already-running
container; recreate it to apply them. A container-only update does not
require modifying OCI resources. Always review `terraform plan` separately
before making OCI infrastructure changes.

## Deploy a pre-built release

Follow the [VPN host requirements](#vpn-host-requirements) and generate `.env`
with Terraform as described above. Never upload `.env`, actual `.tfvars`,
PSKs or `.tfstate` to GitHub. If the GHCR package is private, authenticate on
the VPN host using a GitHub personal access token **(classic)** with only the
`read:packages` scope and permission to the package:

```bash
read -rsp 'GitHub token: ' GHCR_TOKEN; echo
printf '%s' "$GHCR_TOKEN" | docker login ghcr.io -u YOUR_GITHUB_USERNAME --password-stdin
unset GHCR_TOKEN
```

The project's public GHCR images can be pulled anonymously. In production,
select a successful release's verified multi-platform index digest from the
[release workflow summary](releasing.md#verification-and-recovery). Replace
`sha256:REPLACE_WITH_VERIFIED_INDEX_DIGEST` with that full digest before
running these commands. Do not deploy a candidate tag or a release whose
publication failed:

```bash
export VPN_IMAGE=ghcr.io/jariolaine/oci-strongswan-vpn@sha256:REPLACE_WITH_VERIFIED_INDEX_DIGEST
docker compose pull strongswan
docker compose up -d --no-build --pull never --force-recreate --no-deps strongswan
docker compose logs --tail=120 strongswan
```

Docker pulls the platform matching the Linux host automatically. The image
reuses the existing runtime environment, host networking, `NET_ADMIN` and
health check. Recreating the service briefly interrupts the VPN. To update,
choose and verify the desired release digest, pull, and repeat the `up` command. To
roll back, repeat with the previous known-good digest; OCI infrastructure
does not need to be reapplied for an image-only update.

For a local source build instead, unset `VPN_IMAGE`, then use the original
`docker compose build` commands above. Keep the image selection in your
shell or service launcher (Terraform regenerates `.env`).

GitHub documentation: [publishing Docker images](https://docs.github.com/en/actions/tutorials/publish-packages/publish-docker-images)
and [working with the Container registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry).

## Teardown and cleanup

To stop only the Linux VPN runtime, run:

```bash
docker compose down
```

If you also intend to delete the **OCI CPE and IPSec connection managed by
this Terraform state**, first inspect the destruction plan:

```bash
terraform -chdir=terraform plan -destroy
terraform -chdir=terraform destroy
```

These commands are destructive: ensure the connection is no longer needed,
back up important Terraform state, and review the plan before confirming.
Provide the required Terraform inputs securely. Never share the saved
state or the plan output.
The existing DRG is an input, not a resource this project creates. Terraform
also manages the local root `.env`, which may be removed on destroy. Execute
`docker compose down` first, while `.env` still exists.

After an unclean container stop, inspect `ip -d link show xfrm-oci1` and
`ip -d link show xfrm-oci2`. Delete a leftover interface only after verifying
that it belongs to this VPN; never automatically remove unrelated host links.

After deploying or replacing the container, follow [verification](verification.md) and [health checks](health-checks.md).
