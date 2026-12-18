"""Code Improvement Agent: suggests corrections and produces an improved version of the code.

Strategy: the LLM (if available) rewrites the code; its answer is accepted only if it compiles and
keeps all function/class names. Otherwise, safe rule-based fixes (tools/auto_fixer.py) are used.
"""
import ast
import difflib

import llm_client
from agents.base import LLM_SYSTEM, llm_enabled, make_result, numbered, safe_agent
from tools.ast_checker import check_syntax, find_runtime_risks
from tools.auto_fixer import apply_rule_based_fixes
from tools.external_tools import run_bandit, run_pylint

NAME = "Code Improvement Agent"


def _definitions(code):
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return set()
    return {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}


def _llm_improve(code, findings, warnings):
    """Return (improved_code, changes, summary) or None."""
    listing = "\n".join(
        f"- {f['id']} (line {f['line']}, {f['severity']}): {f['message']}" for f in findings[:40]
    ) or "(none)"
    prompt = (
        "Rewrite the student's Python code to fix the listed problems.\n"
        "Rules: keep the program's purpose and ALL existing function/class names and signatures; "
        "make the smallest changes needed; fix real bugs, add docstrings, use descriptive names only "
        "for local variables/parameters; handle empty input and division by zero safely; remove "
        "eval/hard-coded secrets/shell injection. Return the COMPLETE file.\n\n"
        f"Code:\n{numbered(code)}\n\nProblems found:\n{listing}\n\n"
        'Return JSON: {"improved_code": "<full code, no line numbers>", "summary": "<2 sentences>", '
        '"changes": [{"finding_id": "ERR-001", "explanation": "what you changed"}]}'
    )
    try:
        data = llm_client.parse_llm_json(llm_client.call_llm(prompt, system=LLM_SYSTEM, json_mode=True))
    except llm_client.LLMUnavailable as exc:
        warnings.append(f"LLM unavailable: {exc}")
        return None
    except ValueError as exc:
        warnings.append(f"LLM output ignored: {exc}")
        return None
    improved = data.get("improved_code") if isinstance(data, dict) else None
    if not isinstance(improved, str) or not improved.strip():
        warnings.append("LLM returned no improved code; used rule-based fixes.")
        return None
    improved = improved.strip("\n") + "\n"
    if check_syntax(improved):
        warnings.append("LLM code did not compile; used rule-based fixes instead.")
        return None
    if not _definitions(code) <= _definitions(improved):
        warnings.append("LLM code renamed or removed functions; used rule-based fixes instead.")
        return None
    return improved, data.get("changes") or [], str(data.get("summary", ""))


def _issue_counts(code):
    """Quick before/after measurement used to verify the improvement."""
    counts = {"syntax_errors": len(check_syntax(code))}
    if counts["syntax_errors"]:
        return counts
    counts["logic_runtime_risks"] = len(find_runtime_risks(code))
    pylint_findings, warning = run_pylint(code, "E,F,C,R,W", disable=("import-error", "no-name-in-module"))
    if not warning:
        counts["pylint_issues"] = len(pylint_findings)
    bandit_findings, warning = run_bandit(code)
    if not warning:
        counts["security_issues"] = len(bandit_findings)
    return counts


@safe_agent(NAME)
def run(state):
    code = state["code"]
    warnings = []
    findings = []
    for key in ("error_findings", "quality_findings", "security_findings"):
        result = state.get(key)
        if isinstance(result, dict):
            findings += result.get("findings", [])

    method, improved, changes, summary = "rule-based", code, [], ""
    syntax_broken = bool(check_syntax(code))

    # 1) rule-based fixes (always computed; they are the safe fallback)
    rule_code, rule_fixes = apply_rule_based_fixes(code, findings)

    # 2) LLM rewrite (skipped for code that does not compile: the LLM could change too much)
    llm_result = None
    if not syntax_broken and findings and llm_enabled(state, warnings):
        llm_result = _llm_improve(code, findings, warnings)

    if llm_result:
        improved, llm_changes, summary = llm_result
        method = "llm"
        changes = [{"finding_id": c.get("finding_id", ""), "description": str(c.get("explanation", "")),
                    "status": "applied"} for c in llm_changes if isinstance(c, dict)]
    else:
        improved = rule_code
        changes = [{"finding_id": next((f["id"] for f in findings if f.get("rule") == fx["rule"]
                                       and (fx.get("line") is None or f.get("line") == fx.get("line"))), ""),
                    "description": fx["description"], "status": "applied"} for fx in rule_fixes]

    # 3) things still needing a human decision
    handled = {c["finding_id"] for c in changes if c["finding_id"]}
    if method == "llm":
        handled = {f["id"] for f in findings if f["id"] in handled}
    manual = [{"finding_id": f["id"], "description": f"Line {f['line']}: {f['suggestion'] or f['message']}",
               "status": "manual"} for f in findings if f["id"] not in handled and f["category"] != "quality"]
    if syntax_broken and check_syntax(improved):
        warnings.append("The syntax error could not be repaired automatically; follow the suggestion by hand.")

    changed = improved != code
    diff = "".join(difflib.unified_diff(code.splitlines(True), improved.splitlines(True),
                                         "original.py", "improved.py"))
    verification = {"before": _issue_counts(code), "after": _issue_counts(improved)} if changed else {}

    return make_result(NAME, "completed", [], meta={
        "method": method, "warnings": warnings, "changed": changed,
        "fixes_applied": len([c for c in changes if c["status"] == "applied"]),
        "needs_manual_fix": len(manual)},
        improvement={"improved_code": improved, "diff": diff, "changes": changes, "manual": manual,
                     "summary": summary, "verification": verification, "changed": changed,
                     "method": method})
