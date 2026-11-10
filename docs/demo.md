# Demo walkthrough

Run the dependency-free scenario from the repository root:

```bash
python3 demo/scenario.py
```

For structured output:

```bash
python3 demo/scenario.py --json
```

All participants and route inputs are simulated. The scenario makes no AWS calls
and does not send notifications or establish a real delivery.

Explore blocked paths with the same rule layer:

```bash
python3 demo/scenario.py --no-opt-in
python3 demo/scenario.py --no-opt-in --confirm-rescue
python3 demo/scenario.py --missing-route
python3 demo/scenario.py --expired
```

The confirmation flag represents simulated donor consent for this example only.

## The Rescue Circle example

1. A donor offers 25 portions with the declarations needed by the example recipients.
2. The gates evaluate the simulated recipients and route inputs.
3. The planner can initially assign all 25 portions to the nearest eligible recipient.
4. A simulated cancellation excludes that recipient from the recovery plan.
5. Rescue Circle can distribute 15 portions to one remaining recipient and 10 to another.

The script uses actual shared gate and planner functions. It illustrates matching
behavior with controlled inputs; simulated route evidence is not a live AWS route.

Run its deterministic checks:

```bash
python3 -m unittest discover -s demo -p 'test_*.py'
```

## Exercise the full tools

The agent test suite covers tool-level consent, expiry, cancellation, dispatch, and
delivery behavior with infrastructure mocked out:

```bash
bash setup.sh
cd AgentCoreProject/app/WasteNotAgent
uv run pytest tests
```

The separate `uv run python scenario_check.py --live` uses real AWS reads and route calls.
It requires workshop resources, credentials, and account permissions. See the
[AgentCore guide](../AgentCoreProject/README.md#tests-and-the-aws-scenario).
