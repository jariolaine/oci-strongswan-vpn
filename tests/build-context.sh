#!/usr/bin/env bash
# Exercise Docker's real ignore-pattern handling with synthetic files only.
# No live credentials are copied, no base image is pulled, and nothing is pushed.
set -Eeuo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
context="$work/context"
output="$work/output"
mkdir -p "$context/config" "$context/scripts"
cp -- "$root/.dockerignore" "$context/.dockerignore"
printf 'FROM scratch\n' > "$context/Dockerfile"

runtime=(
  config/bird.conf.template
  config/charon.conf
  config/swanctl.conf.template
  scripts/entrypoint.sh
  scripts/render-config.sh
  scripts/snat.sh
  scripts/xfrm.sh
)
excluded=(
  .env .env.production .git/config .github/workflows/ci.yml
  terraform/terraform.tfvars terraform/terraform.tfstate
  terraform/.terraform/providers/private
  config/private.key config/nested/client.pem config/extra.conf
  scripts/private.env scripts/nested/token scripts/install-trivy.sh
  scripts/check_release.py scripts/image_metadata.py
  tests/container-smoke.sh docs/releasing.md
  release-reports/sbom.cdx.json published-reports/image-id.txt
  security-reports/vulnerabilities.json arbitrary-new-directory/credential
)
for path in "${runtime[@]}" "${excluded[@]}"; do
  mkdir -p -- "$context/$(dirname -- "$path")"
  printf 'synthetic context fixture\n' > "$context/$path"
done

# Scratch plus COPY is sufficient to observe the filtered context.
printf 'FROM scratch\nCOPY . /context/\n' | \
  docker buildx build --file - --network none --provenance=false --sbom=false \
    --output "type=local,dest=$output" "$context"

# Dockerfile is explicitly allowed; other than that, only the seven runtime
# inputs may appear. This also fails if an expected file was excluded.
printf '%s\n' "${runtime[@]}" | LC_ALL=C sort > "$work/expected"
(
  cd -- "$output/context"
  find . -type f ! -path './Dockerfile' -printf '%P\n' | LC_ALL=C sort
) > "$work/actual"
diff -u "$work/expected" "$work/actual"
echo 'Docker build context contains only the allowed runtime files.'
