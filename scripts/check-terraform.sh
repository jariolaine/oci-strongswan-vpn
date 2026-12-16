#!/usr/bin/env bash
# Validate only Terraform sources, not a local deployment's inputs or state.
set -Eeuo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
workspace="$(mktemp -d)"
trap 'rm -rf -- "$workspace"' EXIT
mkdir -p -- "$workspace/terraform"

# Explicitly copy only configuration sources/templates and the provider lock.
# No user tfvars, state, plans, credentials, .env, or existing .terraform.
cp -- "$root"/terraform/*.tf "$root"/terraform/*.tftpl \
  "$root"/terraform/.terraform.lock.hcl "$workspace/terraform/"

# Do not use a deployment's Terraform working directory or inherited CLI flags.
unset TF_CLI_ARGS TF_CLI_ARGS_fmt TF_CLI_ARGS_init TF_CLI_ARGS_validate
export TF_DATA_DIR="$workspace/terraform/.terraform"
export TF_IN_AUTOMATION=true

terraform -chdir="$workspace/terraform" fmt -check -diff -recursive
terraform -chdir="$workspace/terraform" init -backend=false -input=false -lockfile=readonly -no-color
terraform -chdir="$workspace/terraform" validate -no-color
