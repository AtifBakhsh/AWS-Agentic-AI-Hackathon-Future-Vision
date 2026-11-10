# Architecture and boundaries

MealMatch has an offline scenario and an AWS-backed Strands agent that share the
same deterministic allocation rules. The AWS WasteNot starter remains the integration base.

## Shared decision layer

`gates.py` evaluates food and recipient constraints. `planner.py` ranks eligible
candidates and splits quantities without inventing capacity. A required result other
than `pass` blocks an allocation. Tools return checks and exclusions as structured
Decision Receipts rather than a private reasoning transcript.

The rules use recorded food conditions, Halal declarations, dietary tags, allergen
information, capacity, arrival evidence, and receiving windows. Their conclusions
depend on the supplied data.

## Offline scenario

`demo/scenario.py` runs with Python's standard library and the shared pure domain
modules. It uses simulated recipients and route inputs. It does not call AWS, invoke
a model, send notifications, or record a real delivery. The scenario demonstrates
how the planner can split cancelled portions; simulated ETAs are not AWS verification.

## AWS agent path

AgentCore invokes `main.py`, which validates the prompt and constructs a Strands
agent. MealMatch tools read existing donor, recipient, and driver tables. Table names
come from SSM parameters under `/app/workshop/wastenot/` in `us-west-2`.

Amazon Location Routes supplies route evidence. Great-circle distance is a ranking
input, not a substitute for routed distance or ETA. Missing evidence is reported as
unverified and blocks the associated action.

The runtime can explicitly select an optional AgentCore Gateway integration. It
needs configured authentication and independently validated deployed tools. The
checked-in legacy Lambda adapter is disabled and returns `unsupported` rather than
execute the starter's unsafe placeholder operations. Use the default local MealMatch
tool mode for this prototype. Local tests do not verify a live gateway binding.

## State and consent

The prototype stores listings, allocations, cancellations, dispatch, and delivery
state in memory. It does not write transaction records into the workshop tables.
Restarting a process loses its state.

Matching previews are read-only. Executing allocations requires explicit donor
confirmation. Rescue Circle requires recorded donor opt-in or explicit confirmation.
Delivery requires explicit confirmation and dispatch prerequisites. Impact is derived
from confirmed portions; environmental and cost figures are estimates from the
repository's constants, not measurements or independently verified savings.

## Prototype boundaries

The repository provides a runnable offline scenario and AWS integration code. It
does not establish a production deployment. In particular:

- **Persistence and isolation:** there is no durable allocation ledger, authenticated
  multi-user session isolation, or cross-process transaction coordinator.
- **External actions:** simulated dispatch and delivery records do not prove that a
  driver accepted a trip, a recipient was notified, or food arrived.
- **Data quality:** food declarations and recipient records need operational
  verification; the code does not independently certify Halal status or food safety.
- **Receiving windows:** required schedule data must be populated; missing windows
  block allocation rather than imply that a recipient is always available.
- **Infrastructure:** the AWS path expects existing workshop resources, permissions,
  model access, and account-specific configuration. A clone does not provision the
  entire workshop environment.
- **Operations:** production auditing, durable consent evidence, request idempotency
  across processes, alerting, recovery, and load testing require further design.

Tests verify deterministic prototype behavior. Live routing, AgentCore deployment,
gateway authentication, and model invocation need verification in the intended AWS account.
