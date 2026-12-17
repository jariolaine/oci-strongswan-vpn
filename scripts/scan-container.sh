#!/usr/bin/env bash
# Scan only a local image, report all findings, and block fixable HIGH/CRITICAL.
set -Eeuo pipefail

readonly trivy="${1:?Usage: scan-container.sh TRIVY IMAGE REPORT_DIRECTORY}"
readonly image="${2:?Missing local image}"
readonly reports="${3:?Missing report directory}"

mkdir -p -- "$reports"
# Do not mistake reports from an earlier invocation for fresh results.
for file in image-id.txt sbom.cdx.json vulnerabilities.json fixable-high-critical.txt; do
  if [[ -e "$reports/$file" || -L "$reports/$file" ]]; then
    printf 'Refusing to overwrite existing scan report: %s\n' "$reports/$file" >&2
    exit 1
  fi
done

image_id=$(docker image inspect "$image" --format '{{.Id}}')
[[ "$image_id" =~ ^sha256:[a-f0-9]{64}$ ]]
readonly image_id
printf '%s\n' "$image_id" > "$reports/image-id.txt"

assert_image() {
  if [[ "$(docker image inspect "$image" --format '{{.Id}}')" != "$image_id" ]]; then
    echo 'Local image identity changed during scanning' >&2
    exit 1
  fi
}

require_report() {
  if [[ ! -s "$1" ]]; then
    printf 'Missing or empty security report: %s\n' "$1" >&2
    exit 1
  fi
}

# Use a fresh, private per-invocation cache. The first scan downloads the
# vulnerability DB, subsequent scans reuse that snapshot. No cross-run cache.
cache_dir=$(mktemp -d)
trap 'rm -rf -- "$cache_dir"' EXIT
common=(image --image-src docker --scanners vuln --no-progress --cache-dir "$cache_dir")

assert_image
"$trivy" "${common[@]}" --format cyclonedx --output "$reports/sbom.cdx.json" \
  --ignore-unfixed=false --exit-code 0 "$image"
require_report "$reports/sbom.cdx.json"

assert_image
"$trivy" "${common[@]}" --skip-db-update --format json \
  --output "$reports/vulnerabilities.json" \
  --severity UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL --ignore-unfixed=false --exit-code 0 "$image"
require_report "$reports/vulnerabilities.json"

# Fail on malformed or unexpected JSON instead of attesting invalid reports.
python3 - "$reports/sbom.cdx.json" "$reports/vulnerabilities.json" <<'PY'
import json
import sys
with open(sys.argv[1], encoding="utf-8") as file:
    sbom = json.load(file)
with open(sys.argv[2], encoding="utf-8") as file:
    vulnerabilities = json.load(file)
if not isinstance(sbom, dict) or sbom.get("bomFormat") != "CycloneDX":
    raise SystemExit("Expected CycloneDX SBOM")
if not isinstance(vulnerabilities, dict) or vulnerabilities.get("SchemaVersion") != 2:
    raise SystemExit("Expected Trivy JSON vulnerability report (schema 2)")
PY

assert_image
scan_status=0
"$trivy" "${common[@]}" --skip-db-update --format table \
  --output "$reports/fixable-high-critical.txt" --severity HIGH,CRITICAL \
  --ignore-unfixed --exit-code 1 "$image" || scan_status=$?

# Preserve and print the blocking report even when the vulnerability gate fails.
if [[ -f "$reports/fixable-high-critical.txt" ]]; then
  cat "$reports/fixable-high-critical.txt"
fi
assert_image
if (( scan_status != 0 )); then
  exit "$scan_status"
fi
require_report "$reports/fixable-high-critical.txt"
