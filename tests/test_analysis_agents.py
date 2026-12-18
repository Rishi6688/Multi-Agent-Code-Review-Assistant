"""Error / Quality / Security agents on the golden sample (see docs/expected_findings_golden.md)."""
from agents import error_agent, quality_agent, security_agent, submission_agent
from tests.helpers import GOLDEN, GOLDEN_BROKEN, needs


def prepare(code, use_llm=False):
    state = {"code": code, "use_llm": use_llm}
    submission_agent.run(state)
    return state


def run_all(state):
    state["error_findings"] = error_agent.run(state)
    state["quality_findings"] = quality_agent.run(state)
    state["security_findings"] = security_agent.run(state)
    return state


def by_rule(result):
    return {(f["rule"], f["line"]) for f in result["findings"]}


def test_golden_error_agent_finds_logic_and_runtime_risks():
    result = error_agent.run(prepare(GOLDEN))
    assert result["status"] == "completed" and result["meta"]["syntax_error"] is False
    assert {("range-skips-first", 3), ("div-by-zero-risk", 5), ("div-by-zero-risk", 9)} <= by_rule(result)
    assert [f["id"] for f in result["findings"]] == ["ERR-001", "ERR-002", "ERR-003"]


def test_syntax_error_stops_everything_else():
    state = run_all(prepare(GOLDEN_BROKEN))
    errors = state["error_findings"]
    assert errors["meta"]["syntax_error"] is True and len(errors["findings"]) == 1
    assert errors["findings"][0]["line"] == 8 and errors["findings"][0]["source"] == "compile"
    assert state["quality_findings"]["status"] == "skipped"
    assert state["security_findings"]["status"] == "skipped"


@needs("pylint")
def test_golden_quality_agent():
    result = quality_agent.run(prepare(GOLDEN))
    rules = by_rule(result)
    assert ("C0114", 1) in rules and ("C0116", 8) in rules and ("C0116", 11) in rules
    assert ("W0123", 12) in rules
    names = {f["message"] for f in result["findings"] if f["rule"] == "short-name"}
    assert any("'l'" in m for m in names) and any("'a'" in m for m in names)


@needs("bandit")
def test_golden_security_agent():
    result = security_agent.run(prepare(GOLDEN))
    assert ("B307", 12) in by_rule(result)


def test_clean_program_has_no_errors_or_security_issues():
    code = open("samples/extra_samples/09_clean_program.py", encoding="utf-8").read()
    state = run_all(prepare(code))
    assert state["error_findings"]["findings"] == []
    assert state["security_findings"]["findings"] == []
    assert [f for f in state["quality_findings"]["findings"] if f["severity"] != "low"] == []


def test_agents_survive_missing_tools(monkeypatch):
    import tools.external_tools as ext
    monkeypatch.setattr(ext, "tool_installed", lambda name: False)
    state = run_all(prepare(GOLDEN))
    assert state["quality_findings"]["status"] == "completed"
    assert any("Pylint" in w for w in state["quality_findings"]["meta"]["warnings"])
    assert any(f["rule"] == "eval-used" for f in state["security_findings"]["findings"])
    assert state["error_findings"]["status"] == "completed"


def test_llm_findings_are_added_but_never_duplicate_tool_findings(fake_llm):
    fake_llm(lambda prompt: {"findings": [
        {"line": 5, "severity": "medium", "message": "Possible ZeroDivisionError: divisor is not checked", "suggestion": "x"},
        {"line": 2, "severity": "low", "message": "Variable t is a vague name for a running total", "suggestion": "rename"},
        {"line": 400, "severity": "high", "message": "Hallucinated line number problem", "suggestion": ""}]})
    result = error_agent.run(prepare(GOLDEN, use_llm=True))
    llm = [f for f in result["findings"] if f["source"] == "llm"]
    assert len(llm) == 2 and all(f["line"] != 5 for f in llm)
    assert not any(f["line"] == 400 for f in result["findings"])


def test_llm_failure_is_a_warning_not_a_crash(fake_llm):
    import llm_client
    def boom(prompt):
        raise llm_client.LLMUnavailable("quota")
    fake_llm(boom)
    result = error_agent.run(prepare(GOLDEN, use_llm=True))
    assert result["status"] == "completed" and len(result["findings"]) == 3
    assert any("quota" in w for w in result["meta"]["warnings"])
    fake_llm(lambda prompt: "this is not json")
    assert error_agent.run(prepare(GOLDEN, use_llm=True))["status"] == "completed"


def test_unexpected_exception_becomes_failed_result(monkeypatch):
    import agents.error_agent as module
    monkeypatch.setattr(module, "find_runtime_risks", lambda code: 1 / 0)
    result = error_agent.run(prepare(GOLDEN))
    assert result["status"] == "failed" and "ZeroDivisionError" in result["error"]


@needs("bandit")
def test_bandit_ids_on_security_sample():
    code = open("samples/extra_samples/08_security_hardcoded_and_shell.py", encoding="utf-8").read()
    result = security_agent.run(prepare(code))
    assert {"B105", "B605"} <= {f["rule"] for f in result["findings"]}
