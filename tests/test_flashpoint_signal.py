import asyncio
import importlib.util
import json
from pathlib import Path
import httpx
import pytest

MODULE_PATH = Path(__file__).resolve().parents[1] / "src" / "signals" / "flashpoint.py"
SPEC = importlib.util.spec_from_file_location("flashpoint_signal", MODULE_PATH)
flashpoint = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(flashpoint)


def test_build_market_poll_request_synthetic_defaults():
    req = flashpoint.build_market_poll_request("Will CPI fall below 2.5%?", 0.62)
    assert req["method"] == "tools/call"
    assert req["params"]["name"] == "panel"
    assert req["params"]["arguments"]["action"] == "create_and_run"
    assert req["params"]["arguments"]["context"]["confirm_spend"] is False
    assert req["params"]["arguments"]["context"]["market_yes_probability"] == 0.62


def test_build_market_poll_request_validates_inputs():
    with pytest.raises(ValueError):
        flashpoint.build_market_poll_request("Q?", 1.5)
    with pytest.raises(ValueError):
        flashpoint.build_market_poll_request("Q?", 0.5, mode="invalid")


def test_authenticate_wallet_and_fetch_signal():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/auth/wallet/challenge":
            return httpx.Response(200, json={"nonce": "n1", "message_to_sign": "Sign n1"})
        if request.url.path == "/auth/wallet/token":
            body = json.loads(request.content)
            assert body["signature"] == "sig:Sign n1"
            return httpx.Response(200, json={"token": "jwt-test-token"})
        if request.url.path == "/mcp":
            assert request.headers["Authorization"] == "Bearer jwt-test-token"
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": {"yes_share": 0.48}})
        return httpx.Response(404)

    async def run():
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            token = await flashpoint.authenticate_wallet("0xabc", lambda msg: f"sig:{msg}", client=client)
            assert token == "jwt-test-token"
            res = await flashpoint.fetch_main_street_signal("Will CPI fall below 2.5%?", 0.62, token, client=client)
            assert res["result"]["yes_share"] == 0.48

    asyncio.run(run())
