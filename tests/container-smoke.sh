#!/usr/bin/env bash
# This script is fed to bash inside an isolated container; it never starts
# charon, creates XFRM interfaces, accesses OCI, or uses real VPN credentials.
set -Eeuo pipefail

# The container must not include the unused Pebble service manager.
if command -v pebble >/dev/null 2>&1 || [[ -e /usr/bin/pebble ]]; then
  echo 'Unexpected Pebble binary in container image' >&2
  exit 1
fi

for program in swanctl bird birdc ip iptables sysctl sed awk base64 grep; do
  command -v "$program" >/dev/null
done
test -x /usr/lib/ipsec/charon
test -f /usr/lib/ipsec/plugins/libstrongswan-vici.so
for script in /entrypoint.sh /usr/local/bin/{render-config,xfrm,snat}.sh; do
  test -x "$script"
  bash -n "$script"
done

export VPN_OCI_TUN_1_IP=192.0.2.1 VPN_OCI_TUN_2_IP=198.51.100.1
export VPN_OCI_TUN_1_PSK='ci-test-secret-one' VPN_OCI_TUN_2_PSK='ci-test-secret-two'
export VPN_CPE_IDENTIFIER=vpn.example.invalid VPN_ROUTER_ASN=64555
export VPN_ROUTER_PREFIXES=10.10.0.0/24 VPN_ROUTER_IP=10.10.0.1
export VPN_OCI_TUN_1_LOCAL_CIDR=169.254.10.1/30 VPN_OCI_TUN_1_PEER_CIDR=169.254.10.2/30
export VPN_OCI_TUN_2_LOCAL_CIDR=169.254.20.1/30 VPN_OCI_TUN_2_PEER_CIDR=169.254.20.2/30
export VPN_OCI_REJECT_PREFIXES=192.0.2.0/24
export VPN_OCI_ACCEPT_DEFAULT_ROUTE=false

/usr/local/bin/render-config.sh
bird -p -c /etc/bird/bird.conf
for config in /etc/bird/bird.conf /etc/swanctl/swanctl.conf; do
  test "$(stat -c '%a' "$config")" = 600
  if grep -Eq '\$\{VPN_[A-Za-z0-9_]+\}' "$config"; then
    echo "Unresolved configuration template in $config" >&2
    exit 1
  fi
done
grep -Fq 'if net = 0.0.0.0/0 then reject;' /etc/bird/bird.conf
grep -Fq 'if_id_in = 1001' /etc/swanctl/swanctl.conf
grep -Fq 'if_id_in = 1002' /etc/swanctl/swanctl.conf
grep -Fq "secret = 0s$(printf '%s' "$VPN_OCI_TUN_1_PSK" | base64 -w 0)" /etc/swanctl/swanctl.conf

# A missing PSK must fail before any VPN process or host network operation.
if VPN_OCI_TUN_1_PSK='' /usr/local/bin/render-config.sh >/dev/null 2>&1; then
  echo 'Missing PSK was unexpectedly accepted' >&2
  exit 1
fi
echo 'Container smoke checks passed.'
