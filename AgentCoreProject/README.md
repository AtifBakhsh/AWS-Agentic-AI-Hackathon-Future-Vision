# MealMatch · AgentCore project

This directory contains the Strands application, the legacy WasteNot gateway adapter, and
the declarative AgentCore deployment configuration. Start with the
[repository overview](../README.md) for the product and offline scenario.

## Local setup

Requirements: Python 3.10+ and [uv](https://docs.astral.sh/uv/). From the repository root:

```bash
bash setup.sh
cd AgentCoreProject/app/WasteNotAgent
uv run pytest tests
```

The setup script prepares the Python environment and a local deployment configuration
from the checked-in example. It preserves existing application code and configuration.
Default setup does not create AWS resources or deploy anything.

The offline scenario needs no package installation:

```bash
# Run from the repository root.
python3 demo/scenario.py
```

## Application structure

| Path | Responsibility |
| --- | --- |
| `app/WasteNotAgent/main.py` | Validate incoming prompts and invoke the Strands agent. |
| `app/WasteNotAgent/mealmatch/gates.py` | Deterministic food, recipient, and route checks. |
| `app/WasteNotAgent/mealmatch/planner.py` | Rank eligible recipients and split portions. |
| `app/WasteNotAgent/mealmatch/tools.py` | Registration, matching, cancellation, rescue, dispatch, delivery, and impact. |
| `app/WasteNotAgent/mealmatch/repository.py` | Read workshop data using SSM-discovered DynamoDB tables. |
| `app/WasteNotAgent/mealmatch/routing.py` | Obtain route evidence from Amazon Location Routes. |
| `app/WasteNotAgent/mealmatch/receipt.py` | Return structured action results without contact information. |
| `agentcore/` | Deployment example, target configuration, and schema references. |
| `lambda_functions/wastenot/` | Legacy adapter, disabled in favor of the safe runtime tools. |

## AWS prerequisites

The AWS-backed agent requires credentials, a permitted Bedrock model, the AgentCore
CLI, and existing workshop resources in **`us-west-2`**. This repository does not
provision the seeded DynamoDB tables.

Resource discovery expects these SSM parameters:

| Parameter | Value |
| --- | --- |
| `/app/workshop/wastenot/donors-table` | Existing donor table name. |
| `/app/workshop/wastenot/recipients-table` | Existing recipient table name. |
| `/app/workshop/wastenot/drivers-table` | Existing driver table name. |

Use the configured AWS identity to verify access before invoking the live scenario:

```bash
aws sts get-caller-identity --region us-west-2 --no-cli-pager
```

The agent identity needs read access to the relevant SSM parameters and DynamoDB
tables, permission to calculate routes, and Bedrock model invocation permission.
Use permissions scoped to the existing resources. The included IAM policy template
must be reviewed and narrowed to the verified table resources in your account.

Recipient rows need `receiving_from` and `receiving_until` as timezone-aware ISO 8601
timestamps. Missing or invalid values remain unverified and block matching; the
original workshop rows may need this data added through an authorised operational
process. The repository does not silently populate or write these fields.

## Configuration and deployment

`agentcore/agentcore.json` is a local, ignored file because deployment configuration
can contain credentials. `agentcore/agentcore.example.json` is the checked-in starting
point. Review the configuration and target account before deployment.

```bash
# Run from the repository root, after installing the AgentCore CLI.
bash setup.sh --validate

# Explicitly deploy the reviewed configuration to AWS.
bash setup.sh --deploy
```

Run `agentcore status` and `agentcore logs` from this directory to inspect a deployment.
Successful local tests do not establish that an AWS account has the required
resources, permissions, model access, or deployment quota.

The JSON schema is authoritative. Follow [AGENTS.md](AGENTS.md) and the type definitions
in `agentcore/.llm-context/` when editing deployment configuration. Resource names are
identities: changing a resource name can replace a deployed resource.

## Tests and the AWS scenario

```bash
cd app/WasteNotAgent
uv run pytest tests
```

Tests use deterministic inputs and mocked infrastructure. The separate
`uv run python scenario_check.py --live` exercises AWS-backed reads and route calls and
requires the prerequisites above. It does not invoke a language model. Route API calls
can incur AWS charges; allocation records remain in process memory.

See [the runtime guide](app/WasteNotAgent/README.md) for tool behavior and
[architecture](../docs/architecture.md) for prototype boundaries.
