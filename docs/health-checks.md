# Health checks

The Compose service `strongswan` has a local container health check.
It probes:

| Probe | What it checks |
| --- | --- |
| `swanctl --stats` | VICI socket/charon responsiveness |
| `birdc show status` | BIRD daemon responsiveness |
| `/usr/local/bin/xfrm.sh check` | Expected XFRM interfaces, IDs and inside IPv4 addresses |

The configured interval is 30 seconds, timeout is 10 seconds, retries is
3 and start period is 45 seconds. The check suppresses command output.
A Compose health status does not establish that IPsec/IKE, BGP or
end-to-end application connectivity is working.

## Inspect health

From the repository root on the VPN host:

```bash
docker compose ps strongswan
docker compose logs --tail=120 strongswan
```

If the container is running, execute the probes individually to identify
which fails:

```bash
docker compose exec strongswan swanctl --stats
docker compose exec strongswan birdc show status
docker compose exec strongswan /usr/local/bin/xfrm.sh check
```

A managed process exit causes the entrypoint to clean up and exit.
The supplied Compose file has the restart policy commented out; adjust
it deliberately according to your operational needs. A Docker health
check alone does not restart an unhealthy container.

## Verify real VPN reachability

Check both IKE/CHILD SAs, BGP sessions, advertised/imported routes and the
live OCI tunnel state using [verification](verification.md). Then test
the intended application path from both the host and a Docker workload.
Use [logging](logging.md) for diagnostics, redacting sensitive data before
sharing output.
