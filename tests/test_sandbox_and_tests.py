import subprocess
import sys

import config
import pytest
from agents import error_agent, improvement_agent, quality_agent, security_agent, submission_agent, test_agent
from tests.helpers import GOLDEN, GOLDEN_BROKEN
from tools import sandbox
from tools.test_generator import generate_offline_specs, render_pytest_file, validate_llm_specs


def run_one(code, spec, timeout=None):
    return sandbox.run_specs(code, [spec], "subprocess")[0]


def call(expr, **extra):
    return {"kind": "call", "call": expr, "description": expr, **extra}


def test_sandbox_pass_fail_error_and_exception_expectation():
    code = "def add(a, b):\n    return a + b\n\ndef boom():\n    return 1 / 0\n"
    assert run_one(code, call("add(2, 3)", expected_literal="5"))["status"] == "passed"
    assert run_one(code, call("add(2, 3)", expected_literal="6"))["status"] == "failed"
    assert run_one(code, call("add(0.1, 0.2)", expected_literal="0.3"))["status"] == "passed"  # tolerance
    assert run_one(code, call("boom()", check="no_exception"))["status"] == "error"
    assert run_one(code, call("boom()", expect_exception="ZeroDivisionError"))["status"] == "passed"
    assert run_one(code, call("missing()"))["status"] == "error"


def test_sandbox_timeout_on_infinite_loop(monkeypatch):
    monkeypatch.setattr(config, "SANDBOX_TIMEOUT", 1)
    result = run_one("def spin():\n    while True:\n        pass\n", call("spin()", check="no_exception"))
    assert result["status"] == "timeout"


def test_sandbox_blocks_network_shell_and_outside_writes(tmp_path):
    outside = tmp_path / "evil.txt"
    code = (
        "import socket, os, subprocess\n"
        "def net():\n    socket.create_connection(('example.com', 80))\n"
        "def shell():\n    os.system('echo hi')\n"
        "def popen():\n    subprocess.run(['echo', 'hi'])\n"
        f"def write():\n    open({str(outside)!r}, 'w').write('x')\n"
        "def inside():\n    open('ok.txt', 'w').write('x')\n    return 'fine'\n")
    for name in ("net", "shell", "popen", "write"):
        result = run_one(code, call(f"{name}()", check="no_exception"))
        assert result["status"] == "error" and "sandbox" in result["message"].lower(), name
    assert not outside.exists()
    assert run_one(code, call("inside()", expected_literal="'fine'"))["status"] == "passed"


def test_program_tests_use_stdin_and_capture_output():
    code = "name = input()\nprint('Hello,', name)\n"
    ok = run_one(code, {"kind": "program", "stdin": "Sam\n", "expected_stdout": "Hello, Sam", "description": "p"})
    bad = run_one(code, {"kind": "program", "stdin": "Sam\n", "expected_stdout": "Bye", "description": "p"})
    crash = run_one("print(1/0)\n", {"kind": "program", "stdin": "", "description": "p"})
    assert ok["status"] == "passed" and bad["status"] == "failed" and crash["status"] == "error"
    assert "ZeroDivisionError" in crash["message"]


def test_module_crash_still_lets_earlier_functions_be_tested():
    code = "def ok():\n    return 7\n\nprint(1 / 0)\n"
    assert run_one(code, call("ok()", expected_literal="7"))["status"] == "passed"


def test_offline_specs_for_golden():
    specs, info = generate_offline_specs(GOLDEN)
    calls = {s["call"] for s in specs if s["kind"] == "call"}
    assert {"calc([1, 2, 3])", "calc([])", "divide(10, 0)"} <= calls
    assert any(s["kind"] == "program" for s in specs)  # top-level print() calls


def test_doctest_examples_become_real_assertions():
    code = 'def double(n):\n    """Double.\n\n    >>> double(4)\n    8\n    """\n    return n + 2\n'
    specs, _ = generate_offline_specs(code)
    doctests = [s for s in specs if s["source"] == "doctest"]
    assert doctests and run_one(code, doctests[0])["status"] == "failed"


def test_validate_llm_specs_rejects_hallucinated_calls():
    data = {"tests": [
        {"description": "ok", "call": "add(1, 2)", "expected": 3},
        {"description": "unknown function", "call": "nope(1)", "expected": 3},
        {"description": "not a call", "call": "__import__('os').system('ls')", "expected": 1},
        {"description": "no expectation", "call": "add(1, 1)"},
        {"description": "exception", "call": "add(1, 'a')", "expect_exception": "TypeError"}]}
    specs = validate_llm_specs(data, {"add"})
    assert [s["call"] for s in specs] == ["add(1, 2)", "add(1, 'a')"]


def prepare(code, use_llm=False):
    state = {"code": code, "use_llm": use_llm}
    submission_agent.run(state)
    state["error_findings"] = error_agent.run(state)
    return state


def test_test_agent_on_golden_and_improved_comparison():
    state = prepare(GOLDEN)
    state["quality_findings"] = quality_agent.run(state)
    state["security_findings"] = security_agent.run(state)
    state["improvement_result"] = improvement_agent.run(state)
    result = test_agent.run(state)
    summary = result["meta"]["summary"]
    assert result["status"] == "completed" and 0 < summary["passed"] < summary["total"]
    assert result["meta"]["improved_summary"]["total"] == summary["total"]
    failing = [f for f in result["findings"] if f["category"] == "test"]
    assert failing and failing[0]["id"].startswith("TST-")


def test_test_agent_skips_on_syntax_error():
    result = test_agent.run(prepare(GOLDEN_BROKEN))
    assert result["status"] == "skipped"


def test_ai_tests_with_wrong_expectation_are_reported_as_failed(fake_llm):
    fake_llm(lambda p: {"tests": [{"description": "wrong on purpose", "call": "find_largest([1, 5, 2])", "expected": 99},
                                  {"description": "right", "call": "find_largest([1, 5, 2])", "expected": 5}],
                        "program_tests": []} if "Write test cases" in p else {"findings": []})
    code = open("samples/extra_samples/09_clean_program.py", encoding="utf-8").read()
    result = test_agent.run(prepare(code, use_llm=True))
    ai = [t for t in result["tests"] if t["source"] == "llm"]
    assert [t["result"]["status"] for t in ai] == ["failed", "passed"]


def test_exported_pytest_file_really_runs(tmp_path):
    specs, _ = generate_offline_specs(GOLDEN)
    for number, spec in enumerate(specs, 1):
        spec["id"] = f"TC-{number:03d}"
    (tmp_path / "submission.py").write_text(GOLDEN, encoding="utf-8")
    (tmp_path / "test_submission.py").write_text(render_pytest_file(specs), encoding="utf-8")
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--rootdir", str(tmp_path)],
                         cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert run.returncode == 1, run.stdout + run.stderr  # some pass, some fail, none broken
    assert "passed" in run.stdout and "failed" in run.stdout and "error" not in run.stdout.lower().split("passed")[-1]
