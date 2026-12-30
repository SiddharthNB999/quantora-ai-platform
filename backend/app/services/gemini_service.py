"""Gemini AI Financial Research Assistant.

Rules enforced:
- Uses configurable GEMINI_MODEL_ID (default: gemini-3.5-flash).
- NEVER silently substitutes a different model ID.
- NEVER exposes GEMINI_API_KEY to the browser.
- Executes real backend tools and cites sources & timestamps.
- Clearly returns GEMINI_NOT_CONFIGURED if the key is absent.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.services.gemini_tools import GEMINI_TOOL_DECLARATIONS, TOOL_REGISTRY


SYSTEM_INSTRUCTION = """You are QUANTORA AI Analyst, a disciplined financial research assistant.
NON-NEGOTIABLE RULES:
1. NEVER fabricate prices, financials, news, economic indicators, or probability forecasts.
2. ALWAYS invoke the provided backend tools to gather real evidence before stating numbers.
3. Explicitly separate OBSERVED facts, CALCULATED metrics, INFERRED sentiment, and AI interpretation.
4. Always cite provider name, data freshness/delay label, and timestamp from tool results.
5. Never guarantee future price outcomes. If tools return INSUFFICIENT_DATA, state that clearly.
6. Do NOT act as the numerical forecasting engine — use `run_forecast` for probabilities."""


async def run_gemini_chat(db: Session, user_message: str, explanation_mode: str = "SIMPLE") -> dict[str, Any]:
    settings = get_settings()
    model_id = settings.gemini_model_id

    if not settings.gemini_api_key:
        # Honest status — never fake an AI response or silently swap models.
        # Still provide grounded backend diagnostic context so the user gets immediate value.
        provider_snapshot = TOOL_REGISTRY["get_provider_status"](db)
        freshness = TOOL_REGISTRY["get_data_freshness"](db)
        return {
            "status": "GEMINI_NOT_CONFIGURED",
            "model_id": model_id,
            "reply": (
                f"Gemini API is not configured yet (target model: `{model_id}`). "
                "Add `GEMINI_API_KEY` to your backend `.env` file and restart FastAPI to enable "
                "natural-language research with automated tool calling.\n\n"
                "Meanwhile, all 16 verified backend tools remain directly runnable in this screen. "
                f"Current verified system snapshot: {provider_snapshot['total_providers']} providers registered "
                f"({provider_snapshot['status_summary']}), market freshness: `{freshness['latest_market_freshness']}`."
            ),
            "tool_calls": [
                {"name": "get_provider_status", "result": provider_snapshot},
                {"name": "get_data_freshness", "result": freshness},
            ],
            "citations": ["local_db:data_source_registry", "local_db:market_prices"],
        }

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent"
    mode_hint = (
        "Explain in plain beginner-friendly language."
        if explanation_mode.upper() == "SIMPLE"
        else "Provide rigorous quantitative terminology and statistical nuance."
    )
    contents: list[dict[str, Any]] = [
        {"role": "user", "parts": [{"text": f"[{mode_hint}]\n\n{user_message}"}]}
    ]
    executed_tools: list[dict[str, Any]] = []
    citations: list[str] = []

    async with httpx.AsyncClient(timeout=30.0) as client:
        # Up to 4 tool-calling turns
        for _ in range(4):
            payload = {
                "system_instruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
                "contents": contents,
                "tools": [{"function_declarations": GEMINI_TOOL_DECLARATIONS}],
            }
            resp = await client.post(url, params={"key": settings.gemini_api_key}, json=payload)
            if resp.status_code != 200:
                return {
                    "status": "GEMINI_ERROR",
                    "model_id": model_id,
                    "reply": (
                        f"Gemini API returned HTTP {resp.status_code} for configured model `{model_id}`. "
                        "No fallback model was substituted silently. Verify GEMINI_API_KEY and GEMINI_MODEL_ID."
                    ),
                    "error_detail": resp.text[:400],
                    "tool_calls": executed_tools,
                    "citations": citations,
                }
            data = resp.json()
            candidates = data.get("candidates", [])
            if not candidates:
                return {
                    "status": "GEMINI_EMPTY_RESPONSE",
                    "model_id": model_id,
                    "reply": "Gemini returned no candidates for this prompt.",
                    "tool_calls": executed_tools,
                    "citations": citations,
                }
            model_content = candidates[0].get("content", {})
            parts = model_content.get("parts", [])
            func_calls = [p["functionCall"] for p in parts if "functionCall" in p]

            if not func_calls:
                text_out = "\n".join(p.get("text", "") for p in parts if "text" in p).strip()
                return {
                    "status": "OK",
                    "model_id": model_id,
                    "reply": text_out,
                    "tool_calls": executed_tools,
                    "citations": list(dict.fromkeys(citations)),
                }

            contents.append(model_content)
            response_parts = []
            for fc in func_calls:
                fn_name = fc.get("name", "")
                fn_args = fc.get("args", {}) or {}
                fn = TOOL_REGISTRY.get(fn_name)
                if not fn:
                    result: Any = {"error": f"Unknown tool: {fn_name}"}
                else:
                    try:
                        result = fn(db, **fn_args)
                    except Exception as exc:
                        result = {"error": f"Tool execution error: {exc}"}
                executed_tools.append({"name": fn_name, "args": fn_args, "result": result})
                citations.append(f"tool:{fn_name}")
                response_parts.append({
                    "functionResponse": {
                        "name": fn_name,
                        "response": {"content": json.loads(json.dumps(result, default=str))},
                    }
                })
            contents.append({"role": "user", "parts": response_parts})

    return {
        "status": "OK",
        "model_id": model_id,
        "reply": "Reached maximum tool-call depth. Review the executed tool evidence below.",
        "tool_calls": executed_tools,
        "citations": list(dict.fromkeys(citations)),
    }
