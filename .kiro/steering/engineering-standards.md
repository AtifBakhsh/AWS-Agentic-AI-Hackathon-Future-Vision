---
inclusion: always
---

# Engineering Standards

## Research Before Implementation
- **Always inspect the actual repository** before changing code
- Use connected AWS, AgentCore, and Strands MCP documentation
- Never invent APIs, schemas, fields, or paths
- Query AWS resources and SSM parameters to discover existing identifiers

## AWS Configuration
- **Target Region**: us-west-2 (all deployments)
- **CLI Commands**: Add `--no-cli-pager` to all AWS CLI commands
- **Resource Reuse**: Query SSM for existing resource identifiers; do not create new DynamoDB tables or services unless explicitly requested

## Code Quality Standards

### Python Standards
- Use type hints for all function signatures
- Write short, focused comments explaining "why" not "what"
- Keep functions focused on single responsibilities
- Write clear, descriptive docstrings for tools

### Strands Agent Tools
- Local tools use the `@tool` decorator
- Include clear docstrings with parameter descriptions
- Return structured responses for decision transparency

## AgentCore Configuration
- After editing `agentcore.json`, always run `agentcore validate`
- Runtime `envVars` must be arrays: `[{"name":"KEY","value":"VALUE"}]`
- **Never write placeholder variables** like `${VARIABLE}` into `agentcore.json`
- Use actual values or fetch from SSM/environment at runtime

## Testing & Validation
- Prefer backward-compatible changes
- Write deterministic tests (no random data in assertions)
- Clearly label seeded and simulated demo data
- Never fabricate matches, routes, notifications, deliveries, or metrics
