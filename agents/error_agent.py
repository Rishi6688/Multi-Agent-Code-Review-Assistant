"""Code Error Detection Agent: syntax errors, runtime risks and logic mistakes."""
from agents.base import llm_enabled, llm_review, make_result, safe_agent
from tools.ast_checker import check_syntax, find_runtime_risks
from tools.external_tools import run_pylint
from tools.finding_utils import dedupe_findings, number_findings, sort_findings

NAME = "Code Error Detection Agent"


@safe_agent(NAME)
def run(state):
    code = state["code"]
    warnings, tools_run = [], []

    # 1) compile: exact syntax errors. If it fails we stop here (nothing else can parse the code).
    syntax = check_syntax(code)
    tools_run.append("compile")
    if syntax:
        number_findings(syntax, "ERR")
        return make_result(NAME, "completed", syntax, meta={
            "syntax_error": True, "tools_run": tools_run, "warnings": warnings})

    findings = []
    # 2) AST risk patterns
    findings += find_runtime_risks(code)
    tools_run.append("ast")

    # 3) Pylint: errors only (undefined names, wrong calls ...)
    pylint_findings, warning = run_pylint(
        code, "E,F", disable=("import-error", "no-name-in-module", "E0401", "E0611"))
    if warning:
        warnings.append(warning)
    else:
        tools_run.append("pylint")
        findings += pylint_findings

    # 4) LLM logic review (told what the tools already found)
    if llm_enabled(state, warnings):
        findings += llm_review(
            "Find logical mistakes and runtime errors (wrong conditions, off-by-one, wrong return "
            "values, unhandled empty input, type errors). Do NOT report style or security issues.",
            "error", "llm-logic", code, findings, warnings)
        tools_run.append("llm")

    findings = number_findings(sort_findings(dedupe_findings(findings)), "ERR")
    return make_result(NAME, "completed", findings, meta={
        "syntax_error": False, "tools_run": tools_run, "warnings": warnings})
