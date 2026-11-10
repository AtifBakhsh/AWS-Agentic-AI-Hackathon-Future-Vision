# MealMatch runtime

MealMatch extends the WasteNot Strands agent with deterministic food matching and
the Rescue Circle cancellation recovery workflow. `main.py` is the AgentCore HTTP
entrypoint; `mealmatch/` contains the domain rules and tools.

## Install and test

From this directory, with Python 3.10+ and uv installed:

```bash
uv sync --frozen --group dev
uv run pytest tests
```

The [offline scenario](../../../README.md#try-it-locally) runs independently of the
model runtime with simulated inputs. AWS-backed operation requires the existing
workshop resources described in the [AgentCore guide](../../README.md).

## Tool workflow

| Tool | Behavior |
| --- | --- |
| `register_surplus` | Record food declarations, quantity, holding conditions, and Rescue Circle consent. |
| `find_matches` | Preview eligible recipients; allocation requires an explicit request and donor confirmation. |
| `record_cancellation` | Release a recipient's active allocation. |
| `run_rescue_circle` | Recheck and redistribute available portions, excluding cancelled recipients. |
| `dispatch_driver` | Select an available driver only when route and required safety checks permit dispatch. |
| `confirm_delivery` | Require explicit `CONFIRM` before changing delivery state. |
| `get_impact` | Report confirmed portions and estimated impact using the prototype's constants. |
| `reset_demo` | Clear in-memory state without modifying workshop tables. |

`find_matches` previews by default. To allocate through the direct tool interface,
supply `allocate=True` and `donor_confirmed=True` only after obtaining the donor's
authorisation. Rescue Circle requires the listing's recorded opt-in or separate
explicit donor confirmation.

Tools default to the most recently registered listing when no listing ID is supplied.
This is convenient for the single-session prototype; it does not provide tenant or
user isolation.

Every tool returns a `decision_receipt` with the action, listing ID, checks,
exclusions, allocations, route evidence, next action, data-source label, and notes.
Failure and unverified results are explicit. Private reasoning, contact fields,
tokens, and credentials do not belong in receipts.

## Runtime configuration

`BEDROCK_MODEL_ID` selects the Bedrock model. The target AWS region is `us-west-2`.
Use a model identifier available to the runtime's account and region.
`MEALMATCH_TOOL_MODE=local` is the default and selects the safe MealMatch tools.

The optional MCP gateway uses the CLI-injected
`AGENTCORE_GATEWAY_WORKSHOP_GATEWAY_URL`, with `GATEWAY_URL` as a fallback. Its OAuth
configuration uses `GATEWAY_TOKEN_ENDPOINT`, `GATEWAY_CLIENT_ID`,
`GATEWAY_CLIENT_SECRET`, and `GATEWAY_SCOPE`. A `GATEWAY_CLIENT_SECRET_PARAMETER`
can instead reference an SSM SecureString. Configure secrets outside version control.
Gateway configuration must be complete before explicitly selecting
`MEALMATCH_TOOL_MODE=gateway`. The checked-in legacy Lambda adapter deliberately
returns `unsupported`; it cannot perform safe matching or delivery. Supply a separately
validated tool integration before using gateway mode.

For AgentCore local development, run `agentcore dev` from `AgentCoreProject/` after
preparing its local configuration and AWS prerequisites. Local development of the
Strands agent still invokes AWS services and may incur charges.

## Data and safety boundaries

Workshop donor, recipient, and driver records are read through SSM-discovered table
names. Required receiving-window data must be populated before allocation can pass.
Allocation and delivery records are in-memory prototype state. No real delivery or
notification is established by a tool response alone.

Safety gates implement repository rules using recorded declarations. They do not
independently certify food or replace a verified operational process.
See [architecture and limitations](../../../docs/architecture.md).
