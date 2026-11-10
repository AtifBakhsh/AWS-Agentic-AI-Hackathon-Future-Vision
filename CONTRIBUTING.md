# Contributing to MealMatch

MealMatch builds on the AWS WasteNot starter. Preserve its resource discovery and
agent conventions when extending it. Read [AgentCoreProject/AGENTS.md](AgentCoreProject/AGENTS.md)
and [.kiro/steering](.kiro/steering/) before changing agent behavior.

## Development

```bash
bash setup.sh
cd AgentCoreProject/app/WasteNotAgent
uv run pytest tests
```

The offline scenario runs from the repository root with `python3 demo/scenario.py`.
Use clearly labelled fixtures; do not present simulated routes, notifications,
deliveries, or impact as real activity.

## Changes worth reviewing

- Describe the user-visible problem and resulting behavior.
- Keep safety decisions in deterministic Python gates and preserve failure evidence.
- Add focused tests for allocation, consent, expiry, and delivery changes.
- Update docs when changing commands, tool contracts, or deployment configuration.
- Run relevant tests and `git diff --check` before opening a pull request.

Never commit credentials, deployment secrets, contact details, `.env` files, or live
`agentcore.json` configuration. Report sensitive issues using [SECURITY.md](SECURITY.md).

AWS deployment is a separate, explicit action. Local checks should not create cloud
resources, mutate workshop tables, send notifications, or incur model charges.
