"""Small LLM client for Gemini and OpenAI (plain HTTPS, no vendor SDK needed).

Agents call `llm_client.call_llm(...)`. If no key is configured, `llm_available()` is False and the
agents fall back to tool-only analysis, so the whole project also runs offline.
"""
import json
import re

import requests

import config


class LLMUnavailable(Exception):
    """Raised when no provider is configured or the API call fails."""


def active_provider():
    """Return 'gemini', 'openai' or None, depending on configuration."""
    choice = config.LLM_PROVIDER
    if choice == "none":
        return None
    if choice in ("gemini", "auto") and config.GEMINI_API_KEY:
        return "gemini"
    if choice in ("openai", "auto") and config.OPENAI_API_KEY:
        return "openai"
    return None


def llm_available():
    return active_provider() is not None


def describe_llm():
    provider = active_provider()
    if provider == "gemini":
        return f"Gemini ({config.GEMINI_MODEL})"
    if provider == "openai":
        return f"OpenAI ({config.OPENAI_MODEL})"
    return "not configured (tool-only mode)"


def call_llm(prompt, system="", json_mode=True, temperature=0.1):
    """Send one prompt and return the model's text. Raises LLMUnavailable on any failure."""
    provider = active_provider()
    if provider is None:
        raise LLMUnavailable("No LLM API key configured (set GEMINI_API_KEY or OPENAI_API_KEY).")
    try:
        if provider == "gemini":
            return _call_gemini(prompt, system, json_mode, temperature)
        return _call_openai(prompt, system, json_mode, temperature)
    except LLMUnavailable:
        raise
    except requests.RequestException as exc:
        raise LLMUnavailable(f"LLM request failed: {exc}") from exc
    except (KeyError, IndexError, ValueError) as exc:
        raise LLMUnavailable(f"Unexpected LLM response format: {exc}") from exc


def _post(url, headers, payload):
    last = None
    for _attempt in range(2):  # one retry on rate limit / server error
        response = requests.post(url, headers=headers, json=payload, timeout=config.LLM_TIMEOUT)
        if response.status_code in (429, 500, 502, 503, 504):
            last = response
            continue
        if response.status_code >= 400:
            raise LLMUnavailable(f"LLM API error {response.status_code}: {response.text[:200]}")
        return response.json()
    raise LLMUnavailable(f"LLM API busy ({last.status_code}). Try again shortly.")


def _call_gemini(prompt, system, json_mode, temperature):
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           f"{config.GEMINI_MODEL}:generateContent")
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature},
    }
    if system:
        payload["systemInstruction"] = {"parts": [{"text": system}]}
    if json_mode:
        payload["generationConfig"]["responseMimeType"] = "application/json"
    data = _post(url, {"x-goog-api-key": config.GEMINI_API_KEY,
                       "Content-Type": "application/json"}, payload)
    parts = data["candidates"][0]["content"]["parts"]
    return "".join(part.get("text", "") for part in parts)


def _call_openai(prompt, system, json_mode, temperature):
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    payload = {"model": config.OPENAI_MODEL, "messages": messages, "temperature": temperature}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    data = _post(f"{config.OPENAI_BASE_URL.rstrip('/')}/chat/completions",
                 {"Authorization": f"Bearer {config.OPENAI_API_KEY}",
                  "Content-Type": "application/json"}, payload)
    return data["choices"][0]["message"]["content"]


def parse_llm_json(text):
    """Extract a JSON object/array from model text (handles ``` fences and extra prose)."""
    if not text:
        raise ValueError("empty LLM response")
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    for opener, closer in (("{", "}"), ("[", "]")):
        start, end = cleaned.find(opener), cleaned.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(cleaned[start:end + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError("LLM response was not valid JSON")
