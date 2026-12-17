# Local development commands also used by the CI workflow.
# Nothing here deploys a VPN, applies Terraform or publishes an image.
SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

ACTIONLINT ?= actionlint
PLATFORM ?=
export ACTIONLINT PLATFORM
# Keep the development image separate from Compose and registry deployment tags.
override DEV_IMAGE := strongswan-oci-vpn:ci

.PHONY: help lint lint-workflows lint-shell-syntax lint-shellcheck test test-compose test-unit test-context terraform-check check build smoke smoke-image scan ci

help:
	@printf '%s\n' \
		'make lint             Workflow and shell linting' \
		'make test             Synthetic Compose and Python unit tests' \
		'make test-context     Verify Docker build context with synthetic files' \
		'make terraform-check  Format, init and validate an isolated Terraform copy' \
		'make check            Lint, test and Terraform validation' \
		'make build            Build local development image (native by default)' \
		'make smoke            Build and run isolated container smoke test' \
		'make scan             Build, smoke-test and scan; keep reports outside repo' \
		'make ci               All normal CI checks for the local architecture' \
		'' \
		'Optional: PLATFORM=linux/amd64 or PLATFORM=linux/arm64 (native runner recommended).' \
		'Run from a development checkout; no OCI deployment or GHCR publication.'

lint: lint-workflows lint-shell-syntax lint-shellcheck

lint-workflows:
	"$${ACTIONLINT}" -color

lint-shell-syntax:
	@for script in scripts/*.sh tests/*.sh; do bash -n "$$script"; done

lint-shellcheck:
	shellcheck -x scripts/*.sh tests/*.sh

test: test-compose test-unit

test-compose:
	bash tests/compose-config.sh

test-unit:
	python3 -B -m unittest discover -s tests -p 'test_*.py' -v

test-context:
	bash tests/build-context.sh

terraform-check:
	bash scripts/check-terraform.sh

check: lint test terraform-check

build:
	@args=(); \
	if [[ -n "$${PLATFORM}" ]]; then \
		[[ "$${PLATFORM}" == linux/amd64 || "$${PLATFORM}" == linux/arm64 ]]; \
		args=(--platform "$${PLATFORM}"); \
	fi; \
	docker buildx build "$${args[@]}" --pull --load --file Dockerfile --tag "$(DEV_IMAGE)" .; \
	actual=$$(docker image inspect "$(DEV_IMAGE)" --format '{{.Os}}/{{.Architecture}}'); \
	[[ "$$actual" == linux/amd64 || "$$actual" == linux/arm64 ]]; \
	if [[ -n "$${PLATFORM}" ]]; then [[ "$$actual" == "$${PLATFORM}" ]]; fi; \
	docker image inspect "$(DEV_IMAGE)" --format '{{json .Config.Labels}}' | \
		python3 -B scripts/image_metadata.py verify-labels --version dev --revision unknown

# CI invokes smoke-image after a successful separate build step.
# Prefer smoke locally, so the existing tag cannot accidentally be stale.
smoke: build
	$(MAKE) smoke-image

smoke-image:
	@actual=$$(docker image inspect "$(DEV_IMAGE)" --format '{{.Os}}/{{.Architecture}}'); \
	[[ "$$actual" == linux/amd64 || "$$actual" == linux/arm64 ]]; \
	if [[ -n "$${PLATFORM}" ]]; then [[ "$$actual" == "$${PLATFORM}" ]]; fi; \
	docker run --rm -i --platform "$$actual" \
		--network none --cap-drop ALL --security-opt no-new-privileges \
		--entrypoint /bin/bash "$(DEV_IMAGE)" -s < tests/container-smoke.sh

scan: smoke
	@scan_dir=$$(mktemp -d); \
	printf 'Trivy reports: %s/reports\n' "$$scan_dir"; \
	bash scripts/install-trivy.sh "$$scan_dir/bin"; \
	bash scripts/scan-container.sh "$$scan_dir/bin/trivy" "$(DEV_IMAGE)" "$$scan_dir/reports"

ci: check test-context smoke
