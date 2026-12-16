# Verification and troubleshooting

These are live operational checks on the actual VPN host, not CI tests.
Run from the repository root unless stated otherwise. Review results
locally; redact endpoint addresses, route prefixes, OCIDs and identities
before sharing. Always use `ip xfrm state list nokeys` for diagnostic
state listings; ordinary XFRM state dumps can reveal session key material.
Never share unredacted daemon logs, generated configuration, Compose
environment output or Terraform state.

## Local diagnostics

```bash
# Both configured IKE/CHILD connections and SAs
docker compose exec strongswan swanctl --list-conns
docker compose exec strongswan swanctl --list-sas

# BGP and imported/exported routes
docker compose exec strongswan birdc show protocols all
docker compose exec strongswan birdc show route export oci_tun1
docker compose exec strongswan birdc show route export oci_tun2

# XFRM interfaces and policy state (host network namespace)
ip -d link show xfrm-oci1
ip -d link show xfrm-oci2
sudo ip xfrm state list nokeys
sudo ip xfrm policy

# Verify underlay and data routing
# Replace these documentation addresses with your actual endpoint and destination.
ip -4 route get 192.0.2.1
ip -4 route get 198.51.100.1

# Check link availability without requiring a live IKE session
docker compose exec strongswan /usr/local/bin/xfrm.sh check
```

The container's [health check](health-checks.md) is not proof of established IPsec or BGP sessions.

## Verify OCI BGP status via the live API

The included `scripts/verify-oci-bgp.sh` gets the IPSec connection and tunnel
IDs from **Terraform outputs**, then calls `oci network ip-sec-tunnel get`
for **both** tunnels. It prints the live OCI tunnel routing mode, IPSec
status, BGP state, customer ASN and inside peer addresses.

Requirements: Terraform CLI with access to this project's initialized state,
Python 3, the **OCI CLI** (`oci`) and configured OCI CLI credentials/permissions
to read the IPSec tunnels. From the repository root:

```bash
./scripts/verify-oci-bgp.sh
```

The script resolves the Terraform directory relative to its own location, so
you can also invoke it from elsewhere using its absolute path.

The script **fails** when OCI reports a routing mode other than `BGP` or when
an API call fails. It **prints a warning but does not fail** when OCI reports
a BGP state other than `UP`; check the reported state explicitly.

## Interface ownership and crash recovery

`scripts/xfrm.sh` only deletes links it recorded as created by the running
container, and verifies their XFRM interface IDs before deletion. A restart
of the **same container** after interruption can clean its old owned links.
When the container is **replaced** after an unclean stop, the old filesystem
ownership marker is gone; it deliberately refuses to take over a preexisting
`xfrm-oci1`/`xfrm-oci2`. Inspect `ip -d link show` and remove only confirmed
stale interfaces manually on the host (for example, `sudo ip link del dev xfrm-oci1`). Never blindly delete
unrelated host VPN devices.

The CI smoke checks do not replace these live checks, which require a real deployment.

## End-to-end verification

After initial deployment, updates or tunnel recovery:

1. Verify the underlay route to each OCI public endpoint does not use a
   tunnel interface; verify both XFRM interface IDs.
2. Check both IKE/CHILD SAs and both BGP sessions locally. Inspect the
   advertised and imported routes rather than assuming a container
   health status proves connectivity.
3. Check live OCI routing mode and BGP/IPSec state with the read-only CLI
   helper. Terraform outputs alone are not a live check.
4. Test intended application connectivity from the VPN host and from an
   authorized Docker workload using its normal client and destination.
   Confirm return routing for the advertised/SNAT source prefix and
   host forwarding/firewall rules. Do not assume BGP alone establishes
   application reachability.
5. Inspect the SNAT rule counters as described in [configuration](configuration.md#configure-dynamic-snat)
   when host traffic works but Docker workload traffic does not.

Test failover only in a controlled maintenance window or isolated
environment. The local CI smoke test cannot exercise real tunnels,
routing, forwarding, rekey or failover.
