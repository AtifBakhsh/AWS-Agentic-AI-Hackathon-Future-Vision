#!/usr/bin/env bash
# Prepare the checked-in application without replacing source files or creating
# workshop resources. Cloud deployment is always an explicit separate action.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT="$ROOT/AgentCoreProject"
MODE="${1:---local}"

usage() {
  cat <<'HELP'
Usage: ./setup.sh [--local | --validate | --deploy | --help]

  --local     Install locked Python/dev dependencies and prepare a local config
              (default). Does not contact AWS or replace existing configuration.
  --validate  Validate the AgentCore configuration without deploying resources.
  --deploy    Validate and deploy the existing AgentCore configuration to AWS.
              Requires the Node AgentCore CLI, AWS credentials, model access,
              and the pre-provisioned workshop tables/SSM parameters.
  --help      Show this help.

The offline scenario uses only Python's standard library:
  python3 demo/scenario.py
HELP
}

require_command() {
  if ! command -v "$1" >/dev/null 2>&1; then
    printf 'Required command is missing: %s\n' "$1" >&2
    exit 1
  fi
}

case "$MODE" in
  --help|-h) usage; exit 0 ;;
  --local|--validate|--deploy) ;;
  *) usage >&2; exit 2 ;;
esac
if [ "$#" -gt 1 ]; then
  usage >&2
  exit 2
fi

if [ ! -f "$PROJECT/agentcore/agentcore.json" ]; then
  cp "$PROJECT/agentcore/agentcore.example.json" "$PROJECT/agentcore/agentcore.json"
  printf 'Prepared local AgentCore configuration from agentcore.example.json.\n'
fi

if [ "$MODE" = "--local" ]; then
  require_command uv
  (cd "$PROJECT/app/WasteNotAgent" && uv sync --frozen --group dev)
  printf '\nLocal setup ready. Run tests with:\n'
  printf '  cd AgentCoreProject/app/WasteNotAgent && uv run pytest\n'
  printf '\nOffline scenario: python3 demo/scenario.py\n'
  printf 'AWS-backed agent: cd AgentCoreProject && agentcore dev\n'
  exit 0
fi

require_command agentcore
(cd "$PROJECT" && agentcore validate --json)
if [ "$MODE" = "--validate" ]; then
  exit 0
fi

require_command aws
# Check the active identity before invoking the deployment workflow. Never write
# keys, Cognito client secrets, or tokens into versioned configuration.
aws sts get-caller-identity --region us-west-2 --no-cli-pager --query Account --output text
printf 'Deploying existing configuration. Review the CLI plan before accepting.\n'
(cd "$PROJECT" && agentcore deploy)
