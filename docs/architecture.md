# Architecture and internals

## Network design

The topology below shows the full data and control paths. Terraform creates the
OCI IPSec connection and its two Oracle tunnel endpoints; OCI's `CPE` object
represents this host's public endpoint. The container shares the **host**
network namespace (`network_mode: host`), so the XFRM interfaces, routing
decisions and SNAT rules all act directly on the host stack.

```mermaid
flowchart LR
    subgraph HOST["VPN host (Linux)"]
        direction TB
        DOCKER["Docker bridge networks<br/>(docker0 / br-* workloads)"]
        X1["xfrm-oci1<br/>if_id 1001"]
        X2["xfrm-oci2<br/>if_id 1002"]
        ETH["Underlay NIC<br/>default route stays here"]
        subgraph CTN["strongswan container (network_mode: host)"]
            direction TB
            CHARON["charon — IKEv2 daemon<br/>(swanctl over VICI)"]
            BIRD["BIRD 2 — BGP speaker"]
            SNATC["snat.sh — SNAT rule watcher<br/>(TCP dst ports, -o xfrm-oci+)"]
        end
    end

    INTERNET(["Public Internet"])

    subgraph OCI["OCI region"]
        direction TB
        T1["IPSec tunnel 1<br/>Oracle public endpoint"]
        T2["IPSec tunnel 2<br/>Oracle public endpoint"]
        DRG["DRG + DRG route tables"]
        REMOTE["VCN workloads<br/>(remote prefixes)"]
    end

    DOCKER -->|"forwarded traffic<br/>(SNAT'd to host src IP)"| X1
    DOCKER -->|"forwarded traffic"| X2
    BIRD -.->|"BGP TCP 179<br/>over inside /30"| X1
    BIRD -.->|"BGP TCP 179<br/>over inside /30"| X2
    CHARON -.->|"IKEv2/PSK UDP 500"| ETH
    X1 <-->|"XFRM state/if_id<br/>encrypt ⇄ decrypt"| ETH
    X2 <-->|"ESP-in-UDP 4500"| ETH
    ETH <--> INTERNET
    INTERNET <--> T1
    INTERNET <--> T2
    T1 -->|"decrypted ⇄ encapsulated"| DRG
    T2 -->|"decrypted ⇄ encapsulated"| DRG
    DRG <--> REMOTE
```

Reading the data path left to right: Docker workload traffic is routed to
`xfrm-oci1`/`xfrm-oci2`, encrypted by the XFRM state bound through the
matching `if_id`, sent over the host underlay to the Oracle tunnel endpoints,
then delivered to the DRG and the remote VCN; return traffic reverses this
path. BGP sessions run over each tunnel's inside `/30` link, and the underlay
route toward the public tunnel endpoints is never replaced by a route learned
through the VPN.

- `charon` runs without systemd; `swanctl` loads credentials before initiating
  the two IKEv2 connections.
- Each CHILD_SA uses `if_id_in = if_id_out` to bind IPsec policy to one Linux
  XFRM interface.
- `xfrm-oci1` (ID `1001`) and `xfrm-oci2` (ID `1002`) are created **before**
  loading the connections. Interfaces stay up across CHILD_SA/IKE_SA rekeys.
- BIRD peers with OCI across each interface's connected inside tunnel network,
  imports BGP routes subject to the default-route guard and optional CIDR
  exclusions, and advertises only configured local prefixes. Its keepalive
  and hold timers are **60/180 seconds**, graceful-restart awareness is enabled,
  and its per-peer import/export route limits are **100, action `warn`**
  (warning logs only; additional routes are not discarded).
- With SNAT enabled, traffic from selected Docker networks, going **out of an
  XFRM interface** on selected TCP destination ports, is translated to a
  configured or auto-detected VPN host source address.
- Before changing host networking, `render-config.sh` checks required inputs,
  addresses, prefix lists, XFRM settings and placeholder PSKs; it Base64-encodes
  the PSKs and atomically writes mode-`0600` runtime BIRD and `swanctl`
  configuration files. The entrypoint checks BIRD syntax with `bird -p`
  before creating XFRM links or starting `charon`.

## IKE/IPsec characteristics

Both tunnels use IKEv2 with PSK authentication and explicitly configured
proposals: **`aes256-sha384-ecp384`** for IKE and
**`aes256gcm16-modp1536`** for ESP (AES-256-GCM with Phase 2 PFS group 5).
The configured IKE/CHILD rekey times are **8 hours / 1 hour**.

- `encap = yes` forces UDP-encapsulated ESP: **UDP 4500 is required**, along
  with UDP 500 for IKE negotiation. Native ESP forwarding is not normally
  required for this forced-encapsulation setup.
- `mobike = no` disables MOBIKE.
- The local daemon runs DPD checks with `dpd_delay = 30s` and the CHILD_SA
  `dpd_action = restart`; OCI is configured with `dpd_mode = RESPOND_ONLY`.
- The customer gateway initiates with `start_action = start`, while OCI is
  configured `oracle_can_initiate = RESPONDER_ONLY`. This is a deliberate
  customer-initiated tunnel arrangement.

The project intentionally **does not configure PMTUD or TCP MSS clamping**.
The XFRM interface MTU defaults to `1360`, reducing the risk of oversized
inner packets. It does not replace PMTUD or guarantee fragmentation-free
operation.

See [configuration](configuration.md) for runtime SNAT and BGP routing safeguards.

## Authoritative references

- [strongSwan route-based VPN/XFRM](https://docs.strongswan.org/docs/latest/features/routeBasedVpn.html)
- [strongSwan swanctl configuration](https://docs.strongswan.org/docs/latest/swanctl/swanctlConf.html)
- [BIRD 2 documentation](https://bird.nic.cz/doc/bird-2.18.html).
