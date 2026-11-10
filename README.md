<div align="center">

![MealMatch — Every surplus meal deserves a second chance.](docs/assets/mealmatch-banner.svg)

**Food rescue, with a second chance built in.**

AWS Agentic AI Hackathon · Future Vision

A Riyadh-focused agentic AI prototype that matches surplus food to recipients,
checks each allocation in code, and rescues cancelled donations through **Rescue Circle**.

![Hackathon prototype](https://img.shields.io/badge/status-hackathon_prototype-D9EDC2?style=flat-square&labelColor=173B2C)
[![Checks](https://github.com/Atif-Bakhsh/AWS-Agentic-AI-Hackathon-Future-Vision/actions/workflows/ci.yml/badge.svg)](https://github.com/Atif-Bakhsh/AWS-Agentic-AI-Hackathon-Future-Vision/actions/workflows/ci.yml)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![Amazon Bedrock AgentCore](https://img.shields.io/badge/AWS-Bedrock_AgentCore-FF9900?style=flat-square)
![Strands Agents](https://img.shields.io/badge/agents-Strands-46664C?style=flat-square)

[Try locally](#try-it-locally) · [How it works](#how-it-works) · [Architecture](#architecture) · [Developer guide](AgentCoreProject/README.md)

</div>

## The idea

A cancelled pickup should not mean wasted food. MealMatch extends the AWS WasteNot
starter with a recovery workflow: release cancelled portions, check the remaining
recipients, and split the surplus where needed before its safe window closes.

The agent coordinates the conversation. Python decides whether an allocation is
allowed. Each action returns a **Decision Receipt** showing checks, exclusions,
allocations, route evidence, and the next action.

| Capability | What happens |
| --- | --- |
| **Match with constraints** | Check expiry, holding temperature, Halal declarations, dietary needs, allergens, capacity, and arrival feasibility. |
| **Rescue Circle** | Reallocate cancelled portions across eligible recipients with donor authorisation. |
| **Explain the decision** | Return concise rule results and reasons for excluding recipients. |
| **Verify the route** | The AWS path uses Amazon Location Routes; missing evidence blocks allocation or dispatch. |
| **Count confirmed impact** | Count delivered portions after explicit confirmation; keep estimated impact separate from delivery facts. |

## Try it locally

**Python 3.10+ is enough for the offline scenario.** No AWS account, model access, or
package installation is required.

```bash
git clone https://github.com/Atif-Bakhsh/AWS-Agentic-AI-Hackathon-Future-Vision.git
cd AWS-Agentic-AI-Hackathon-Future-Vision
python3 demo/scenario.py
```

The scenario demonstrates matching, cancellation, and Rescue Circle with the actual
gates and allocation planner. Add `--json` for machine-readable output.

![Illustrated Rescue Circle example: 25 cancelled portions split into 15 and 10](docs/assets/rescue-circle.svg)

> **Demo data:** recipients, routes, allocations, and delivery records are simulated.
> The offline scenario makes no AWS calls and does not record real deliveries or impact.

For the Strands agent and AWS integration, follow the [developer guide](AgentCoreProject/README.md).

## How it works

```mermaid
flowchart LR
    A[Register surplus] --> B[Preview eligible matches]
    B --> C[Authorise allocation]
    C --> D{Recipient cancels?}
    D -->|Yes| E[Release portions]
    E --> F{Donor authorised rescue?}
    F -->|No| G[Request confirmation]
    G --> F
    F -->|Yes| H[Recheck and split allocations]
    D -->|No| I[Check route and assign driver]
    H --> I
    I --> J[Explicit delivery confirmation]
    J --> K[Report confirmed impact]
```

In the included scenario, a donor offers **25 portions**. The first recipient can
take them all. After that recipient cancels, Rescue Circle can split the freed
portions into **15 + 10** for two other eligible recipients. These are scenario
inputs, not claims about real donations.

## Architecture

```mermaid
flowchart TB
    subgraph Local[Offline scenario]
        CLI[Python scenario script] --> Rules[Shared gates and planner]
        CLI --> Fixtures[Simulated recipients and route inputs]
    end
    subgraph AWS[AWS agent integration]
        User[Prompt] --> Runtime[Bedrock AgentCore Runtime]
        Runtime --> Agent[Strands agent and Bedrock model]
        Agent --> Tools[MealMatch tools]
        Tools --> Rules
        Tools --> SSM[SSM resource discovery]
        Tools --> DDB[Existing DynamoDB tables: read only]
        Tools --> Routes[Amazon Location Routes]
        Tools --> State[In-memory allocation state]
        Agent -. optional external integration .-> Gateway[AgentCore Gateway]
    end
```

AWS integration targets **`us-west-2`**. Table identifiers are discovered through
SSM under `/app/workshop/wastenot/`; the tool layer reuses existing workshop resources.
Live deployment configuration and credentials stay outside version control.

## Safety and consent

- A failing or unverified required gate blocks the action. Prompt wording cannot waive a gate.
- Missing food information and receiving windows are handled explicitly.
- Allocation and Rescue Circle require the relevant recorded donor authorisation.
- Delivery requires `CONFIRM` and a dispatched, verified route in the AWS tool path.
- Receipts omit credentials and contact fields. Allocation state is simulated and transient.

These are **prototype rule checks**, not independent food certification. Checks
depend on recorded declarations; route evidence depends on its data source; impact
formulas are estimates. See [limitations and deployment requirements](docs/architecture.md#prototype-boundaries).

## Project map

```text
.
├── demo/                           # Dependency-free offline scenario and tests
├── docs/                           # Architecture and demo walkthrough
├── .github/                        # CI, dependency updates, issue and PR templates
├── .kiro/steering/                  # Product, engineering, and security rules
├── setup.sh                        # Local preparation; deployment is explicit
└── AgentCoreProject/
    ├── app/WasteNotAgent/
    │   ├── main.py                 # AgentCore/Strands entrypoint
    │   ├── mealmatch/              # Gates, planner, tools, receipts, and state
    │   ├── tests/                  # Deterministic tests
    │   └── scenario_check.py       # AWS-backed tool scenario
    ├── agentcore/                  # Deployment template, schema context, and CDK
    ├── lambda_functions/wastenot/  # Disabled legacy gateway adapter
    └── tool_specs/                 # Gateway tool schemas
```

## Development

With [uv](https://docs.astral.sh/uv/) installed, prepare the agent environment:

```bash
bash setup.sh
cd AgentCoreProject/app/WasteNotAgent
uv run pytest tests
```

Run the standalone demo checks from the repository root:

```bash
python3 -m unittest discover -s demo -p 'test_*.py'
```

CI runs automated checks without deploying AWS resources.

[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Demo walkthrough](docs/demo.md)

---

Built by [Atif Bakhsh](https://github.com/Atif-Bakhsh) for the **AWS Agentic AI Hackathon — Future Vision**.
Based on the AWS WasteNot starter; extended with MealMatch and Rescue Circle.
