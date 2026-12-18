"""Code Quality Agent: readability, naming, docstrings and coding standards."""
from agents.base import has_syntax_error, llm_enabled, llm_review, make_result, safe_agent
from tools.external_tools import run_pylint
from tools.fallback_checks import basic_quality_checks, short_name_checks
from tools.finding_utils import dedupe_findings, number_findings, sort_findings

NAME = "Code Quality Agent"


@safe_agent(NAME)
def run(state):
    code = state["code"]
    if has_syntax_error(state):
        return make_result(NAME, "skipped", meta={
            "reason": "Syntax error found; fix it first, then resubmit.", "warnings": []})

    warnings, tools_run = [], []
    findings, warning = run_pylint(code, "C,R,W", disable=("too-few-public-methods",))
    if warning:
        warnings.append(warning)
        findings = basic_quality_checks(code)
        tools_run.append("builtin")
        warnings.append("Used built-in basic style checks instead of Pylint.")
    else:
        tools_run.append("pylint")
    findings += short_name_checks(code)  # Pylint accepts names like `l`; students should not
    tools_run.append("builtin-names")

    if llm_enabled(state, warnings):
        findings += llm_review(
            "Review readability only: are variable/function names meaningful, is the structure clear, "
            "are there duplicated code blocks or confusing logic? Do NOT report bugs or security.",
            "quality", "llm-readability", code, findings, warnings)
        tools_run.append("llm")

    findings = number_findings(sort_findings(dedupe_findings(findings)), "QUA")
    return make_result(NAME, "completed", findings, meta={"tools_run": tools_run, "warnings": warnings})
