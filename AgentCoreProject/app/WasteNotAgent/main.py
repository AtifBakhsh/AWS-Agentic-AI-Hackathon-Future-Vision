"""MealMatch's AgentCore entrypoint.

Local MealMatch tools are the default in development and managed runtimes. Set
MEALMATCH_TOOL_MODE=gateway explicitly to use the legacy WasteNot MCP gateway.
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from typing import Any

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from mcp.client.streamable_http import streamablehttp_client
from strands import Agent
from strands.tools.mcp import MCPClient

from model.load import load_model

REGION = "us-west-2"
SYSTEM_PROMPT = """You are WasteNot, a food-rescue coordinator. Classify food and safe
holding time, match nearby recipients by need and distance, exclude any whose dietary
constraints the food violates (a hard rule), dispatch a driver, notify parties, and
record impact."""

# MealMatch adds the Rescue Circle workflow on top of the WasteNot base prompt.
# Safety rules live in tool code, so the prompt must not be trusted to enforce them.
MEALMATCH_PROMPT = (
    SYSTEM_PROMPT
    + """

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
- When the user names an action, call the matching tool right away, passing only
  consent actually given by that user. If the tool requests donor confirmation,
  ask for it and leave the action pending until the user authorizes it:
    "find matches" -> find_matches
    "cancelled" / "record cancellation" -> record_cancellation
    "rescue circle" -> run_rescue_circle
    "dispatch" -> dispatch_driver
    "impact" -> get_impact
- confirm_delivery needs the user's exact word CONFIRM. Do not invent or record
  a delivery otherwise. Do not infer donor_confirmed from a request to preview a
  plan, dispatch_confirmed from matching, or donor opt-in from a prior demo.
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
)


def _https_url(value: str, setting: str) -> str:
    """Reject insecure endpoints before sending an authentication secret."""
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise ValueError(f"{setting} must be an HTTPS URL without embedded credentials")
    return value


def _gateway_token() -> str:
    """Obtain a gateway token without persisting or logging its client secret."""
    endpoint = _https_url(os.environ.get("GATEWAY_TOKEN_ENDPOINT", ""), "GATEWAY_TOKEN_ENDPOINT")
    client_id = os.environ.get("GATEWAY_CLIENT_ID", "")
    secret = os.environ.get("GATEWAY_CLIENT_SECRET", "")
    parameter = os.environ.get("GATEWAY_CLIENT_SECRET_PARAMETER", "")
    if parameter:
        import boto3

        secret = boto3.client("ssm", region_name=REGION).get_parameter(Name=parameter, WithDecryption=True)[
            "Parameter"
        ]["Value"]
    if not client_id or not secret:
        raise ValueError("Gateway mode requires a client ID and a client secret or SecureString parameter")
    body = urllib.parse.urlencode(
        {
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": secret,
            "scope": os.environ.get("GATEWAY_SCOPE", ""),
        }
    ).encode()
    request = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            token = json.load(response).get("access_token")
    except Exception:
        raise RuntimeError("Gateway authentication failed; check the configured endpoint and credentials") from None
    if not isinstance(token, str) or not token:
        raise RuntimeError("Gateway authentication returned no access token")
    return token


def _gateway_client() -> MCPClient:
    url = _https_url(
        os.environ.get("AGENTCORE_GATEWAY_WORKSHOP_GATEWAY_URL") or os.environ.get("GATEWAY_URL", ""),
        "GATEWAY_URL",
    )
    token = _gateway_token()
    return MCPClient(lambda: streamablehttp_client(url, headers={"Authorization": f"Bearer {token}"}))


app = BedrockAgentCoreApp()


@app.entrypoint
def handler(event: Any) -> dict[str, str]:
    """Validate the request before any model, credentials, or tool initialization."""
    if not isinstance(event, dict):
        raise ValueError("Invocation payload must be a JSON object")
    prompt = event.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt must be a non-empty string")
    mode = os.environ.get("MEALMATCH_TOOL_MODE", "local").lower()
    if mode not in {"local", "gateway"}:
        raise ValueError("MEALMATCH_TOOL_MODE must be local or gateway")
    model = load_model()
    if mode == "gateway":
        with _gateway_client() as gateway:
            agent = Agent(
                model=model, system_prompt=MEALMATCH_PROMPT, tools=gateway.list_tools_sync(), callback_handler=None
            )
            return {"result": str(agent(prompt))}

    from mealmatch import MEALMATCH_TOOLS

    agent = Agent(model=model, system_prompt=MEALMATCH_PROMPT, tools=MEALMATCH_TOOLS, callback_handler=None)
    return {"result": str(agent(prompt))}


if __name__ == "__main__":
    app.run()
