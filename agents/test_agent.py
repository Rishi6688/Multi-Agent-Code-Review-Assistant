"""Test Case Generation Agent: creates test cases, runs them in the sandbox, reports results."""
import ast

import llm_client
from agents.base import LLM_SYSTEM, has_syntax_error, llm_enabled, make_result, numbered, safe_agent
from tools import sandbox
from tools.finding_utils import make_finding, number_findings
from tools.test_generator import (generate_offline_specs, render_pytest_file, validate_llm_specs)

NAME = "Test Case Generation Agent"


def _llm_specs(code, info, warnings):
    functions = "\n".join(f"- {f['signature']}  {('# ' + f['doc'].splitlines()[0]) if f['doc'] else ''}"
                          for f in info["functions"] if not f["private"] and not f["uses_input"])
    prompt = (
        "Write test cases for this student program. For each public function give calls with the "
        "CORRECT expected return value according to what the function is clearly meant to do "
        "(its name/docstring). Include normal, edge (empty, zero, negative) and error cases. "
        "Only include a test if you are sure of the expected value. Maximum 8 function tests.\n\n"
        f"Code:\n{numbered(code)}\n\nFunctions:\n{functions or '(none)'}\n\n"
        'Return JSON: {"tests": [{"description": "...", "call": "add(2, 3)", "expected": 5}, '
        '{"description": "...", "call": "divide(1, 0)", "expect_exception": "ZeroDivisionError"}], '
        '"program_tests": [{"description": "...", "stdin": "5\\n", "expected_stdout": "..."}]}. '
        '"expected" must be the JSON value the call returns. Use "program_tests" only for programs '
        "that read input; otherwise return an empty list."
    )
    try:
        data = llm_client.parse_llm_json(llm_client.call_llm(prompt, system=LLM_SYSTEM, json_mode=True))
    except llm_client.LLMUnavailable as exc:
        warnings.append(f"LLM unavailable for test ideas: {exc}")
        return []
    except ValueError as exc:
        warnings.append(f"LLM test output ignored: {exc}")
        return []
    names = {f["name"] for f in info["functions"]}
    return validate_llm_specs(data, names)


def _summarise(results):
    summary = {"total": len(results), "passed": 0, "failed": 0, "errors": 0, "timeouts": 0}
    for result in results:
        key = {"passed": "passed", "failed": "failed", "error": "errors", "timeout": "timeouts"}.get(
            result["status"], "errors")
        summary[key] += 1
    summary["pass_rate"] = round(100 * summary["passed"] / summary["total"]) if summary["total"] else 0
    return summary


@safe_agent(NAME)
def run(state):
    code = state["code"]
    if has_syntax_error(state):
        return make_result(NAME, "skipped", meta={
            "reason": "Syntax error found; tests cannot run until it is fixed.", "warnings": []})

    warnings = []
    specs, info = generate_offline_specs(code)
    if llm_enabled(state, warnings):
        specs = (_llm_specs(code, info, warnings) + specs)[:18]
    if not specs:
        return make_result(NAME, "skipped", meta={
            "reason": "No testable functions or program entry point found.", "warnings": warnings})
    for number, spec in enumerate(specs, start=1):
        spec["id"] = f"TC-{number:03d}"

    mode = sandbox.effective_mode(state.get("sandbox_mode"))
    if (state.get("sandbox_mode") or "").lower() == "docker" and mode != "docker":
        warnings.append("Docker not found; used the subprocess sandbox instead.")
    results = sandbox.run_specs(code, specs, mode)

    improved_code = (state.get("improvement_result") or {}).get("improvement", {}).get("improved_code")
    improved_results = None
    if improved_code and improved_code != code:
        try:
            ast.parse(improved_code)
            improved_results = sandbox.run_specs(improved_code, specs, mode)
        except SyntaxError:
            warnings.append("Improved code does not compile; it was not tested.")

    tests, findings = [], []
    for index, (spec, result) in enumerate(zip(specs, results)):
        entry = dict(spec)
        entry["result"] = result
        if improved_results:
            entry["improved_result"] = improved_results[index]
        tests.append(entry)
        if result["status"] != "passed":
            severity = "medium" if result["status"] == "failed" else "high"
            findings.append(make_finding(
                "test", f"{spec['id']} {result['status']}: {spec['description']}. {result['message']}",
                severity, None, "Fix the code so this case works, or check the test if it was AI-generated.",
                "test", "failed-test"))
    number_findings(findings, "TST")

    meta = {"summary": _summarise(results), "warnings": warnings, "sandbox_mode": mode,
            "ai_tests": sum(1 for s in specs if s["source"] == "llm")}
    if improved_results:
        meta["improved_summary"] = _summarise(improved_results)
    return make_result(NAME, "completed", findings, meta=meta, tests=tests,
                       pytest_file=render_pytest_file(specs))
