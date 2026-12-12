"""Thin client for any OpenAI-compatible chat API with tool calling."""
import time

import httpx

from . import config


class LLMError(RuntimeError):
    pass


def chat(model: str, messages: list, tools: list) -> tuple[dict, int, int]:
    """Returns (assistant message, total tokens, milliseconds). Retries transient errors."""
    if not config.LLM_API_KEY or not model:
        raise LLMError("Set LLM_API_KEY and MODEL_FAST in the environment.")
    body = {"model": model, "messages": messages, "tools": tools}
    last = ""
    for attempt in range(3):
        start = time.time()
        try:
            r = httpx.post(f"{config.LLM_BASE_URL}/chat/completions", json=body, timeout=90,
                           headers={"Authorization": f"Bearer {config.LLM_API_KEY}"})
            if r.status_code == 200:
                data = r.json()
                tokens = (data.get("usage") or {}).get("total_tokens", 0)
                return data["choices"][0]["message"], tokens, int((time.time() - start) * 1000)
            last = f"HTTP {r.status_code}: {r.text[:300]}"
            if r.status_code not in (408, 429, 500, 502, 503, 504):
                break
        except httpx.HTTPError as exc:
            last = repr(exc)
        time.sleep(25 if "HTTP 429" in last else 2 ** attempt)
    raise LLMError(last)
