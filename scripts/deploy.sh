#!/usr/bin/env bash
# Deploy the checked-out code to one environment. Called by .github/workflows/deploy.yml.
# Onboarding replaces the placeholder below with your host's deploy command.
# Secrets arrive as environment variables from the GitHub environment; never echo them.
set -euo pipefail

ENVIRONMENT="${1:?usage: scripts/deploy.sh staging|production}"
case "$ENVIRONMENT" in
  staging|production) ;;
  *) echo "Unknown environment: $ENVIRONMENT" >&2; exit 2 ;;
esac

echo "Deploying $(git rev-parse --short HEAD) to $ENVIRONMENT"

# --- Replace this block with your host's command (check your host's docs) ---
echo "::error::scripts/deploy.sh is not configured yet. Add your host's deploy command." >&2
exit 1
# ---------------------------------------------------------------------------
