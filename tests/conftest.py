"""Shared fixtures. Tests never call a real LLM: `fake_llm` installs a scripted one."""
import json
import pytest

import config
import llm_client

@pytest.fixture(autouse=True)
def no_real_llm(monkeypatch):
    """By default no test may reach the network."""
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")


@pytest.fixture
def fake_llm(monkeypatch):
    """fake_llm(handler) where handler(prompt) -> dict | str | raises LLMUnavailable."""
    def install(handler):
        calls = []

        def fake_call(prompt, system="", json_mode=True, temperature=0.1):
            calls.append(prompt)
            reply = handler(prompt)
            return reply if isinstance(reply, str) else json.dumps(reply)

        monkeypatch.setattr(llm_client, "llm_available", lambda: True)
        monkeypatch.setattr(llm_client, "call_llm", fake_call)
        return calls
    return install

