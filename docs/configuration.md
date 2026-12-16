# Configuration

Terraform is the source of truth for OCI resources and the generated root
`.env`. Copy the tracked [example](../terraform/terraform.tfvars.example)
to the ignored `terraform/terraform.tfvars` for a new deployment, and provide
the pre-shared keys securely through native Terraform variables. See
[deployment](deployment.md) for the procedure.

Do not edit generated `.env` as a persistent configuration mechanism.
Terraform regenerates it with mode 0600. Recreate the service to apply
changes; updating the image alone does not require reapplying Terraform.

## Required infrastructure inputs

See [variables.tf](../terraform/variables.tf) for all types, required values
and validation. Inputs include tenancy, compartment and existing DRG OCIDs,
region, CPE public IPv4 address and IKE identity, OCI resource display names,
customer BGP ASN, both sets of inside tunnel CIDRs and the advertised local
prefix. The DRG already exists; this configuration creates the CPE and IPSec
connection and manages both tunnels.

The PSKs (`tun_1_shared_secret` and `tun_2_shared_secret`) are sensitive
Terraform inputs. Do not commit them or use real values in public examples.
See [security policy](../SECURITY.md#secrets-and-sensitive-data).

## Container environment

Terraform generates all `VPN_*` values below except `VPN_IMAGE`, which
is a separate Compose image-selection override. The OCI provider supplies
the public tunnel endpoints after the IPSec tunnels are created. The
Compose defaults below match the Terraform defaults for optional values.

| Environment variable | Source / Terraform input | Default or requirement |
| --- | --- | --- |
| `VPN_OCI_TUN_1_IP`, `VPN_OCI_TUN_2_IP` | OCI tunnel public IPs | Required |
| `VPN_OCI_TUN_1_PSK`, `VPN_OCI_TUN_2_PSK` | `tun_1_shared_secret`, `tun_2_shared_secret` | Required, secret |
| `VPN_CPE_IDENTIFIER` | `cpe_identifier` | Required |
| `VPN_ROUTER_ASN` | `customer_bgp_asn` | Required |
| `VPN_ROUTER_PREFIXES` | `router_prefix` | Required |
| `VPN_OCI_ASN` | `oci_bgp_asn` | `31898` |
| `VPN_OCI_REJECT_PREFIXES` | `oci_reject_prefixes` | Empty |
| `VPN_OCI_ACCEPT_DEFAULT_ROUTE` | `oci_accept_default_route` | `false` |
| `VPN_OCI_TUN_1_LOCAL_CIDR`, `VPN_OCI_TUN_1_PEER_CIDR` | `tun_1_customer_interface_ip`, `tun_1_oracle_interface_ip` | Required |
| `VPN_OCI_TUN_2_LOCAL_CIDR`, `VPN_OCI_TUN_2_PEER_CIDR` | `tun_2_customer_interface_ip`, `tun_2_oracle_interface_ip` | Required |
| `VPN_ROUTER_IP` | `router_ip` | Empty (auto-detect) |
| `VPN_XFRM_IF_ID_1`, `VPN_XFRM_IF_ID_2` | `xfrm_if_id_1`, `xfrm_if_id_2` | `1001`, `1002` |
| `VPN_XFRM_MTU` | `xfrm_mtu` | `1360` |
| `VPN_SNAT_ENABLED` | `snat_enabled` | `true` |
| `VPN_SNAT_NETWORKS` | `snat_networks` | `auto` |
| `VPN_SNAT_EXTRA_NETWORKS` | `snat_extra_networks` | Empty |
| `VPN_SNAT_SOURCE_IP` | `snat_source_ip` | Empty (auto-detect) |
| `VPN_SNAT_PORTS` | `snat_ports` | `1522` |
| `VPN_SNAT_REFRESH_SECONDS` | `snat_refresh_seconds` | `15` |
| `VPN_IMAGE` | Shell / Compose override, not Terraform | `strongswan-oci-vpn:local` |

Treat the generated file as a secret even if only some values are sensitive.
The templates in [config/](../config/) are copied into the container and
the entrypoint renders runtime configuration; they are not host configuration
mounts. For image selection and upgrades, see [deployment](deployment.md).

## Configure dynamic SNAT

Terraform inputs and their defaults:

| Terraform input | Default | Effect |
| --- | --- | --- |
| `snat_enabled` | `true` | Enable SNAT reconciler; `false` cleans up its rules |
| `snat_networks` | `"auto"` | Discover connected routes on `docker0` and `br-*` |
| `snat_extra_networks` | `""` | Extra CIDRs for custom bridge interfaces |
| `snat_ports` | `"1522"` | Comma/space/semicolon-separated **TCP** destination ports |
| `snat_source_ip` | `""` | SNAT source IP, blank for host underlay source |
| `snat_refresh_seconds` | `15` | Seconds between network/rule checks |
| `router_prefix` | required | BGP-advertised source prefix (must cover SNAT address) |

Example `terraform/terraform.tfvars` settings:

```hcl
snat_networks        = "auto"
snat_extra_networks  = "172.25.0.0/16"
snat_ports           = "443,1522,8443"
snat_source_ip       = ""  # Detect host's source IP toward OCI tunnel peer
```

The script uses a dedicated `STRONGSWAN_SNAT` iptables NAT chain and installs
one jump per destination port in `POSTROUTING` for `-o xfrm-oci+`. It does
not translate traffic to unrelated internet routes. Docker bridge CIDRs can
change; the watcher updates the rules. The source IP must be routable back
from OCI through a BGP-advertised prefix.

Inspect the configuration and counters:

```bash
docker compose exec strongswan /usr/local/bin/snat.sh show
sudo iptables -t nat -S STRONGSWAN_SNAT
sudo iptables -t nat -S POSTROUTING | grep STRONGSWAN_SNAT
```

## BGP routing safeguards

- `router_prefix` controls what BIRD may advertise, provided the route
  exists in the routing table.
- `oci_reject_prefixes = ""` (default) means **no explicit CIDR exclusion**.
- Independently, `oci_accept_default_route = false` rejects `0.0.0.0/0`
  learned from OCI; this helps prevent losing the host's underlay IKE path.
  Set it to `true` only if you have deliberately engineered a safe route for
  both public OCI tunnel endpoints. **Rejecting only `0.0.0.0/0` does not
  prevent a more-specific imported route from covering an endpoint**.
  Ensure underlay reachability with appropriate host routes and/or BGP import
  filtering; `xfrm.sh` checks the endpoint routes at startup, not continuously.
- OCI's `oci_core_ipsec` resource is created with
  `static_routes = [var.router_prefix]` because the initial IPSec tunnel
  configuration uses static routing. This is a **creation-time placeholder**:
  the tunnel-management resources switch **both tunnels to BGP**, at which
  point OCI ignores that static-route list. BIRD advertises the prefix.
- Do not assume imported routes alone enable OCI transit to particular
  services. OCI DRG route tables and return routing must also be configured.

`VPN_XFRM_IF_ID_1`, `VPN_XFRM_IF_ID_2` and `VPN_XFRM_MTU` are generated
from `xfrm_if_id_1`, `xfrm_if_id_2` and `xfrm_mtu` Terraform variables.
Both interface IDs must be distinct and free on the host.

`router_ip` (rendered as `VPN_ROUTER_IP`) optionally pins BIRD's router ID.
If empty, the renderer calls `snat.sh source-ip`: this uses the
`snat_source_ip` override if set, otherwise the `src` address from
`ip -4 route get` toward the first OCI public tunnel endpoint. The resolved
address is used both as the **BIRD router ID** and as `krt_prefsrc` on
BIRD-installed kernel routes; it must be appropriate for the host and route
advertisements.
