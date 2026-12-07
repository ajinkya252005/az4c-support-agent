"""A tiny client for any OpenAI-compatible chat endpoint, with tool calling. Standard library only.

Set these (or put them in your shell profile):
    LLM_BASE_URL  e.g. http://localhost:11434/v1  (Ollama, free, on your laptop)
                  or https://<your-resource>.openai.azure.com/openai/v1  (Azure for Students)
    LLM_MODEL     e.g. qwen2.5:7b or llama3.1 (Ollama), or your Azure deployment name
    LLM_API_KEY   anything for Ollama; your key for Azure
    LLM_EXTRA     optional JSON added to every request, for a model's own settings,
                  e.g. {"reasoning_effort": "none"} (some GPT models need it for tool calls)

We run your agent with our own model settings, so don't hard-code yours.

    from llm import chat
    msg = chat([{"role": "user", "content": "hi"}], tools=TOOL_SCHEMAS)
    msg["content"], msg.get("tool_calls")   # tool_calls[i]["function"]["name"] / ["arguments"] (a JSON string)
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


def _post(url: str, body: dict, headers: dict, timeout: float) -> dict:
    """POST the chat and return the reply. Newer models (e.g. GPT-5-class on Azure) refuse `temperature` 0 and
    `max_tokens`: when the model says so, ask once more without them."""
    for attempt in range(2):
        req = urllib.request.Request(url, json.dumps(body).encode(), headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace") if e.code == 400 else ""
            if attempt or not any(k in detail for k in ("temperature", "max_tokens")):
                raise
            body = {k: v for k, v in body.items() if k not in ("temperature", "max_tokens")}
    raise AssertionError("unreachable")


def chat(messages: list[dict], tools: list[dict] | None = None, temperature: float = 0.0, timeout: int = 120) -> dict:
    """Send the chat and return the assistant's message: {"role": "assistant", "content": ..., "tool_calls": [...]}."""
    base = os.environ.get("LLM_BASE_URL", "http://localhost:11434/v1").rstrip("/")
    key = os.environ.get("LLM_API_KEY", "ollama")
    body = {"model": os.environ.get("LLM_MODEL", "qwen2.5:7b"), "messages": messages, "temperature": temperature}
    if tools:
        body["tools"] = tools
    body.update(json.loads(os.environ.get("LLM_EXTRA") or "{}"))
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {key}", "api-key": key}
    return _post(f"{base}/chat/completions", body, headers, timeout)["choices"][0]["message"]


if __name__ == "__main__":
    print(chat([{"role": "user", "content": "Say hello in five words."}]).get("content"))
