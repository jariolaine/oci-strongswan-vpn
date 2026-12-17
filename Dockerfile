FROM ubuntu:26.04
# Local images use explicit development metadata. Release builds supply
# the validated version and full commit before the image is tested.
ARG IMAGE_SOURCE=https://github.com/jariolaine/oci-strongswan-vpn
ARG IMAGE_VERSION=dev
ARG IMAGE_REVISION=unknown
LABEL org.opencontainers.image.title="StrongSwan OCI VPN" \
      org.opencontainers.image.description="Dual-tunnel OCI IPsec VPN gateway with BIRD BGP and XFRM" \
      org.opencontainers.image.source="$IMAGE_SOURCE" \
      org.opencontainers.image.url="$IMAGE_SOURCE" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="$IMAGE_VERSION" \
      org.opencontainers.image.revision="$IMAGE_REVISION"

# Run charon directly with swanctl/VICI; configure route-based VPN over XFRM
# interfaces managed by xfrm.sh. No legacy starter, VTI or systemd.
RUN apt-get update \
  && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       strongswan-charon strongswan-swanctl bird2 \
       iproute2 iptables procps mawk util-linux \
  && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y --with-new-pkgs --no-install-recommends \
  && rm -rf /var/lib/apt/lists/*

# Ubuntu 26.04 includes Pebble in its base image.
# This container supervises its own processes through entrypoint.sh
# and does not require the Pebble service manager.
RUN rm -f /usr/bin/pebble

RUN mkdir -p /run/bird /etc/bird /etc/swanctl /run/strongswan-xfrm

# Explicit runtime inputs only. Keep the .dockerignore allowlist in sync.
COPY config/bird.conf.template /tmp/bird.conf.template
COPY config/swanctl.conf.template /tmp/swanctl.conf.template
COPY config/charon.conf /etc/strongswan.d/oci-vpn.conf
COPY scripts/xfrm.sh /usr/local/bin/xfrm.sh
COPY scripts/snat.sh /usr/local/bin/snat.sh
COPY scripts/render-config.sh /usr/local/bin/render-config.sh
COPY scripts/entrypoint.sh /entrypoint.sh

RUN chmod 700 /usr/local/bin/xfrm.sh /usr/local/bin/snat.sh \
              /usr/local/bin/render-config.sh /entrypoint.sh \
  && test -x /usr/lib/ipsec/charon \
  && command -v swanctl \
  && command -v bird \
  && test -f /usr/lib/ipsec/plugins/libstrongswan-vici.so

ENTRYPOINT ["/entrypoint.sh"]
