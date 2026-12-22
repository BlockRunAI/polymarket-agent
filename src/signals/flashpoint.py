"""
Flashpoint MCP primary polling and in-market verification signal helper.

Connects to the Flashpoint Streamable HTTP MCP server (https://api.flashpoint.ai/mcp)
using EIP-191 wallet sign-in and pay-per-call USDC on Base via x402.
Defaults to quote-only mode so real-respondent panels never charge without explicit opt-in.
"""

from __future__ import annotations

from typing import Any, Callable, Optional
import httpx

FLASHPOINT_BASE_URL = "https://api.flashpoint.ai"
FLASHPOINT_MCP_URL = f"{FLASHPOINT_BASE_URL}/mcp"


async def authenticate_wallet(
    address: str,
    sign_message: Callable[[str], str],
    client: Optional[httpx.AsyncClient] = None,
    base_url: str = FLASHPOINT_BASE_URL,
) -> str:
    """Complete Flashpoint EIP-191 wallet sign-in and return a bearer JWT."""
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=20.0)
    try:
        challenge_resp = await http.post(f"{base_url}/auth/wallet/challenge", json={"address": address})
        challenge_resp.raise_for_status()
        challenge = challenge_resp.json()
        nonce = challenge["nonce"]
        message = challenge["message_to_sign"]

        signature = sign_message(message)
        token_resp = await http.post(
            f"{base_url}/auth/wallet/token",
            json={"address": address, "nonce": nonce, "signature": signature},
        )
        token_resp.raise_for_status()
        return token_resp.json()["token"]
    finally:
        if owns_client:
            await http.aclose()


def build_market_poll_request(
    market_question: str,
    market_yes_prob: float,
    audience: str = "US adults 18+",
    mode: str = "synthetic",
    request_id: int = 1,
) -> dict[str, Any]:
    """Build a JSON-RPC MCP tool call to compare prediction-market odds against real-world polling."""
    if mode not in ("synthetic", "real_quote"):
        raise ValueError("mode must be 'synthetic' or 'real_quote'")
    if not 0.0 <= market_yes_prob <= 1.0:
        raise ValueError("market_yes_prob must be between 0.0 and 1.0")

    action = "create_and_run" if mode == "synthetic" else "recruit"
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "tools/call",
        "params": {
            "name": "panel",
            "arguments": {
                "action": action,
                "audience": audience,
                "topic": market_question,
                "context": {
                    "market_yes_probability": round(market_yes_prob, 4),
                    "confirm_spend": False,
                },
            },
        },
    }


async def fetch_main_street_signal(
    market_question: str,
    market_yes_prob: float,
    bearer_token: str,
    audience: str = "US adults 18+",
    mode: str = "synthetic",
    client: Optional[httpx.AsyncClient] = None,
    mcp_url: str = FLASHPOINT_MCP_URL,
) -> dict[str, Any]:
    """Send a quote-safe Flashpoint MCP request and return the parsed JSON-RPC response."""
    payload = build_market_poll_request(
        market_question=market_question,
        market_yes_prob=market_yes_prob,
        audience=audience,
        mode=mode,
    )
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=30.0)
    try:
        resp = await http.post(
            mcp_url,
            json=payload,
            headers={
                "Authorization": f"Bearer {bearer_token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        resp.raise_for_status()
        return resp.json()
    finally:
        if owns_client:
            await http.aclose()
