import os, json, urllib.parse, urllib.request
from bedrock_agentcore.runtime import BedrockAgentCoreApp
from strands import Agent
from strands.models import BedrockModel
from strands.tools.mcp import MCPClient
from mcp.client.streamable_http import streamablehttp_client

REGION = "us-west-2"
MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "us.anthropic.claude-sonnet-4-6")
# The gateway MCP URL is injected by the AgentCore CLI at deploy as
# AGENTCORE_GATEWAY_<NAME>_URL (gateway "workshop-gateway" -> WORKSHOP_GATEWAY).
GATEWAY_URL = os.environ.get("AGENTCORE_GATEWAY_WORKSHOP_GATEWAY_URL", os.environ.get("GATEWAY_URL", ""))
TOKEN_ENDPOINT = os.environ.get("GATEWAY_TOKEN_ENDPOINT", "")
CLIENT_ID = os.environ.get("GATEWAY_CLIENT_ID", "")
CLIENT_SECRET = os.environ.get("GATEWAY_CLIENT_SECRET", "")
SCOPE = os.environ.get("GATEWAY_SCOPE", "")

SYSTEM_PROMPT = """You are WasteNot, a food-rescue coordinator. Classify food and safe
holding time, match nearby recipients by need and distance, exclude any whose dietary
constraints the food violates (a hard rule), dispatch a driver, notify parties, and
record impact."""

# MealMatch adds the Rescue Circle workflow on top of the WasteNot base prompt.
# Safety rules live in tool code, so the prompt must not be trusted to enforce them.
MEALMATCH_PROMPT = SYSTEM_PROMPT + """

You are running as MealMatch, a Riyadh-focused food-rescue coordinator, with local
tools backed by the seeded workshop tables.

Rescue Circle: when an allocation is cancelled, reallocate the freed portions to
eligible rescue recipients before the food expires, splitting across recipients when
no single one can take the full quantity.

Rules you must follow:
- NEVER ask the user for a listing ID. Every tool defaults to the current listing on
  its own. Always call the tool immediately with no listing_id and let it resolve the
  current listing. The only time there is no current listing is right after reset_demo,
  before register_surplus.
- NEVER ask the user "shall I proceed" or for confirmation to move to the next step.
  When the user names an action, call the matching tool right away:
    "find matches" -> find_matches
    "cancelled" / "record cancellation" -> record_cancellation
    "rescue circle" -> run_rescue_circle
    "dispatch" -> dispatch_driver
    "impact" -> get_impact
- The ONLY exception is confirm_delivery, which needs the exact word CONFIRM. Do not
  invent or record a delivery otherwise.
- Expiry, holding temperature, Halal, dietary, allergen, capacity, and
  arrival-before-expiry are enforced in tool code. Never override or excuse a failed
  gate, and never re-run a tool hoping for a different verdict.
- Report only distances and ETAs returned by the tools. Never estimate them yourself.
- Never state that food was delivered until confirm_delivery has succeeded.
- Allocation state is simulated in-memory demo state. Say so when reporting it.
- Never reveal contact details, credentials, or tokens.
- Summarise each step as a short Decision Receipt: checks, exclusions, allocation,
  verified route, next action. Do not narrate private reasoning.

OUTPUT FORMAT - keep it clean and simple:
- Plain text only. Do NOT use markdown tables, pipe characters (|), horizontal
  rules (---), heading marks (#), bold stars, or emojis.
- Use short labelled lines. Example for find_matches:
    Action: Find matches
    Safety checks: all 7 passed
    Allocated: REC-01 gets 25 portions
    Route: 0.04 km, 1 min (verified via AWS Location Routes API)
    Next: Dispatch a driver
- When several gates pass, say "all N checks passed" rather than listing each one,
  unless a gate fails - then name the failed gate and why.
- Keep each reply under about 8 lines. Be crisp and readable, not decorated."""

def _gateway_token():
    body = urllib.parse.urlencode({"grant_type": "client_credentials",
        "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET, "scope": SCOPE}).encode()
    req = urllib.request.Request(TOKEN_ENDPOINT, data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req) as r:
        return json.load(r)["access_token"]

def _gateway_client():
    token = _gateway_token()
    return MCPClient(lambda: streamablehttp_client(GATEWAY_URL,
        headers={"Authorization": f"Bearer {token}"}))

app = BedrockAgentCoreApp()
model = BedrockModel(model_id=MODEL_ID, region_name=REGION)

@app.entrypoint
def handler(event):
    prompt = event.get("prompt", "")
    if GATEWAY_URL:
        gw = _gateway_client()
        with gw:
            agent = Agent(model=model, system_prompt=SYSTEM_PROMPT, tools=gw.list_tools_sync())
            return agent(prompt)
    # No gateway (local `agentcore dev`): fall back to MealMatch local tools.
    from mealmatch import MEALMATCH_TOOLS

    agent = Agent(model=model, system_prompt=MEALMATCH_PROMPT, tools=MEALMATCH_TOOLS)
    return agent(prompt)

# Guard app.run() so the local inspector can import this module without starting a
# second event loop. The AgentCore Runtime container launches main.py as __main__,
# so app.run() still executes on deploy.
if __name__ == "__main__":
    app.run()
