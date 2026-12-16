#!/usr/bin/env bash
# Scan only a locally built/pulled image. Keep the report and fail on fixable
# HIGH/CRITICAL vulnerabilities. Unfixed vulnerabilities remain in the report.
set -Eeuo pipefail
readonly trivy="${1:?Usage: scan-container.sh TRIVY IMAGE REPORT_DIRECTORY}"
readonly image="${2:?Missing local image}"
readonly reports="${3:?Missing report directory}"

mkdir -p -- "$reports"

docker image inspect "$image" --format '{{.Id}}' > "$reports/image-id.txt"
"$trivy" image --image-src docker --scanners vuln --no-progress \
  --format cyclonedx --output "$reports/sbom.cdx.json" --exit-code 0 "$image"

# Use the same vulnerability database for the report and the blocking scan.
"$trivy" image --image-src docker --scanners vuln --no-progress --skip-db-update \
  --format json --output "$reports/vulnerabilities.json" \
  --severity UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL --exit-code 0 "$image"

"$trivy" image --image-src docker --scanners vuln --no-progress --skip-db-update \
  --format table --output "$reports/fixable-high-critical.txt" \
  --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 "$image"
