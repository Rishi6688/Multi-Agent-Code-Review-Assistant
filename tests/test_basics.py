import config
import llm_client
import pytest
from agents import submission_agent
from tools.finding_utils import (clean_llm_findings, dedupe_findings, make_finding, number_findings,
                                 sort_findings)
from tools.language_detect import detect_language


def test_make_finding_normalises_values():
    f = make_finding("error", " msg ", "CRITICAL", "7", "fix", "ast", "rule")
    assert f["severity"] == "medium" and f["line"] == 7 and f["message"] == "msg"
    assert set(f) == {"id", "category", "severity", "line", "message", "suggestion", "source", "rule"}


def test_sort_and_number():
    items = [make_finding("error", "b", "low", 1), make_finding("error", "a", "high", 9),
             make_finding("error", "c", "high", 2)]
    ordered = number_findings(sort_findings(items), "ERR")
    assert [f["id"] for f in ordered] == ["ERR-001", "ERR-002", "ERR-003"]
    assert [f["line"] for f in ordered] == [2, 9, 1]


def test_dedupe_keeps_tool_over_llm_and_keeps_distinct_tool_findings():
    tool = make_finding("error", "Possible ZeroDivisionError: divisor is not checked", "medium", 5, source="ast")
    llm = make_finding("error", "Division by zero error when divisor is zero, not checked", "medium", 5, source="llm")
    other_a = make_finding("quality", "Argument name 'a' is not descriptive.", "low", 8, source="builtin", rule="short-name")
    other_b = make_finding("quality", "Argument name 'b' is not descriptive.", "low", 8, source="builtin", rule="short-name")
    kept = dedupe_findings([llm, tool, other_a, other_b])
    assert tool in kept and llm not in kept and len(kept) == 3


def test_clean_llm_findings_drops_bad_items():
    raw = [{"line": 2, "severity": "high", "message": "Real problem here", "suggestion": "fix"},
           {"line": 999, "message": "Line out of range but message ok"}, {"message": "x"}, "junk", None]
    cleaned = clean_llm_findings(raw, "error", 5)
    assert len(cleaned) == 2 and cleaned[0]["source"] == "llm" and cleaned[1]["line"] is None


def test_parse_llm_json_variants():
    assert llm_client.parse_llm_json('{"a": 1}') == {"a": 1}
    assert llm_client.parse_llm_json('```json\n{"a": 2}\n```') == {"a": 2}
    assert llm_client.parse_llm_json('Sure! Here: {"a": 3} hope it helps') == {"a": 3}
    with pytest.raises(ValueError):
        llm_client.parse_llm_json("no json here")


def test_call_llm_without_key_raises():
    assert not llm_client.llm_available()
    with pytest.raises(llm_client.LLMUnavailable):
        llm_client.call_llm("hi")


@pytest.mark.parametrize("code,filename,expected", [
    ("def f(x):\n    return x\n", None, "python"),
    ("x = 1\nprint(x)", "a.py", "python"),
    ("public class A { public static void main(String[] args) { System.out.println(1); } }", None, "java"),
    ("#include <iostream>\nint main(){ std::cout << 1; }", None, "cpp"),
    ("#include <stdio.h>\nint main(){ printf(\"hi\"); }", None, "c"),
    ("console.log('hi'); const a = 1;", None, "javascript"),
    ("???", None, "unknown"),
])
def test_language_detection(code, filename, expected):
    assert detect_language(code, filename)[0] == expected


def test_submission_agent_normalises_and_validates():
    state = {"code": b"\xef\xbb\xbfdef f():\r\n    return 1\r\n", "filename": "x.py"}
    result = submission_agent.run(state)
    assert result["status"] == "completed" and "\r" not in state["code"] and result["meta"]["supported"]
    assert submission_agent.run({"code": "   \n"})["status"] == "failed"
    assert submission_agent.run({"code": "a\x00b"})["status"] == "failed"
    assert submission_agent.run({"code": "x = 1\n" * (config.MAX_LINES + 1)})["status"] == "failed"
    java = submission_agent.run({"code": "class A {}", "filename": "A.java"})
    assert java["status"] == "completed" and not java["meta"]["supported"]


class _FakeResponse:
    def __init__(self, payload, status=200):
        self._payload, self.status_code, self.text = payload, status, str(payload)

    def json(self):
        return self._payload


def test_gemini_and_openai_request_and_response_shapes(monkeypatch):
    """No network: checks we build the right request and parse the provider's reply format."""
    sent = []

    def fake_post(url, headers=None, json=None, timeout=None):
        sent.append((url, headers, json))
        if "generativelanguage" in url:
            return _FakeResponse({"candidates": [{"content": {"parts": [{"text": '{"ok": "gemini"}'}]}}]})
        return _FakeResponse({"choices": [{"message": {"content": '{"ok": "openai"}'}}]})

    monkeypatch.setattr(llm_client.requests, "post", fake_post)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "g-key")
    assert llm_client.active_provider() == "gemini"
    assert llm_client.parse_llm_json(llm_client.call_llm("hi", system="sys")) == {"ok": "gemini"}
    url, headers, body = sent[-1]
    assert headers["x-goog-api-key"] == "g-key" and body["systemInstruction"] and "g-key" not in url

    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "o-key")
    assert llm_client.active_provider() == "openai"
    assert llm_client.parse_llm_json(llm_client.call_llm("hi", system="sys")) == {"ok": "openai"}
    url, headers, body = sent[-1]
    assert headers["Authorization"] == "Bearer o-key" and body["response_format"] == {"type": "json_object"}


def test_http_error_becomes_llm_unavailable(monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "o-key")
    monkeypatch.setattr(llm_client.requests, "post", lambda *a, **k: _FakeResponse({"error": "bad key"}, 401))
    with pytest.raises(llm_client.LLMUnavailable):
        llm_client.call_llm("hi")
