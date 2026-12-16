#!/usr/bin/env bash
# Validate Compose interpolation without reading the real .env or starting a VPN.
set -Eeuo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

# Use synthetic values only; config --quiet does not print resolved secrets.
env \
  VPN_IMAGE=strongswan-oci-vpn:ci \
  VPN_OCI_TUN_1_IP=192.0.2.1 \
  VPN_OCI_TUN_2_IP=198.51.100.1 \
  VPN_OCI_TUN_1_PSK=ci-test-secret-one \
  VPN_OCI_TUN_2_PSK=ci-test-secret-two \
  VPN_CPE_IDENTIFIER=vpn.example.invalid \
  VPN_ROUTER_ASN=64555 \
  VPN_ROUTER_PREFIXES=10.10.0.0/24 \
  VPN_ROUTER_IP=10.10.0.1 \
  VPN_OCI_TUN_1_LOCAL_CIDR=169.254.10.1/30 \
  VPN_OCI_TUN_1_PEER_CIDR=169.254.10.2/30 \
  VPN_OCI_TUN_2_LOCAL_CIDR=169.254.20.1/30 \
  VPN_OCI_TUN_2_PEER_CIDR=169.254.20.2/30 \
  docker compose --env-file /dev/null -f docker-compose.yml config --quiet

echo 'Compose configuration validation passed.'
