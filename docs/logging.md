# Logging

The container supervises charon, BIRD and (when enabled) the SNAT watcher.
The entrypoint and helpers emit runtime messages; charon writes to stdout
with default log level 1, IKE names and line flushing (see
[charon.conf](../config/charon.conf)). BIRD runs in the foreground.

Compose uses Docker's `json-file` logging driver with `max-size: "1m"`
and `max-file: "1"`. This bounds local log retention and may discard
older troubleshooting evidence. It is not a durable audit log.

## Inspect locally

```bash
docker compose logs --tail=120 strongswan
docker compose logs --since=15m strongswan
docker compose logs --follow strongswan
```

The last command follows live output; stop it with Ctrl+C. Look at
startup/configuration checks, XFRM setup and ownership, charon/VICI,
BGP peer state, SNAT updates and managed process exits. Use the
[verification guide](verification.md) for state and live OCI checks.

## Protect sensitive data

Logs can reveal tunnel addresses, routing information, identities and
infrastructure details, even at normal verbosity. Do not post raw logs,
debug dumps, Docker inspect/environment output, rendered configuration
or Terraform state/plan output. Unredacted XFRM state can reveal
cryptographic key material; use `ip xfrm state list nokeys` instead and
still sanitize host and tunnel identifiers.

Keep debug logging disabled by default. If troubleshooting requires
increased verbosity, collect it locally for the minimum necessary time
and restore normal settings afterward. Redact and inspect all attachments
before sharing. See [security policy](../SECURITY.md#secrets-and-sensitive-data).
