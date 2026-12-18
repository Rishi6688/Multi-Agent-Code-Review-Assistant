"""Security Analysis Agent: unsafe coding patterns."""
from agents.base import has_syntax_error, llm_enabled, llm_review, make_result, safe_agent
from tools.external_tools import run_bandit
from tools.fallback_checks import basic_security_checks
from tools.finding_utils import dedupe_findings, number_findings, sort_findings

NAME = "Security Analysis Agent"


@safe_agent(NAME)
def run(state):
    code = state["code"]
    if has_syntax_error(state):
        return make_result(NAME, "skipped", meta={
            "reason": "Syntax error found; fix it first, then resubmit.", "warnings": []})

    warnings, tools_run = [], []
    findings, warning = run_bandit(code)
    if warning:
        warnings.append(warning)
        findings = basic_security_checks(code)
        tools_run.append("builtin")
        warnings.append("Used built-in basic security checks instead of Bandit.")
    else:
        tools_run.append("bandit")

    if llm_enabled(state, warnings):
        findings += llm_review(
            "Find security risks a scanner may miss (injection, unsafe input handling, secrets in code, "
            "unsafe file paths, weak randomness). Explain the risk in plain words for a student.",
            "security", "llm-security", code, findings, warnings)
        tools_run.append("llm")

    findings = number_findings(sort_findings(dedupe_findings(findings)), "SEC")
    return make_result(NAME, "completed", findings, meta={"tools_run": tools_run, "warnings": warnings})
