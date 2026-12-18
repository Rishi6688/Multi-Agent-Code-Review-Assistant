import ast

import pytest
from agents import error_agent, improvement_agent, quality_agent, security_agent, submission_agent
from tests.helpers import GOLDEN, GOLDEN_BROKEN
from tools.ast_checker import check_syntax, find_runtime_risks
from tools.auto_fixer import apply_rule_based_fixes
from tools.test_generator import analyze_module


def analyse(code, use_llm=False):
    state = {"code": code, "use_llm": use_llm}
    submission_agent.run(state)
    state["error_findings"] = error_agent.run(state)
    state["quality_findings"] = quality_agent.run(state)
    state["security_findings"] = security_agent.run(state)
    return state


def findings_for(*rules):
    return [{"rule": r, "line": None, "id": r} for r in rules]


@pytest.mark.parametrize("name,rule,check", [
    ("03_mutable_default", "mutable-default", lambda c: "items=None" in c and "items = []" in c),
    ("04_bare_except", "bare-except", lambda c: "except Exception:" in c),
    ("10_is_literal", "is-literal", lambda c: "x == 5" in c),
])
def test_rule_fixes_on_extra_samples(name, rule, check):
    code = open(f"samples/extra_samples/{name}.py", encoding="utf-8").read()
    fixed, fixes = apply_rule_based_fixes(code, findings_for(rule))
    assert fixes and check(fixed) and not check_syntax(fixed)
    assert rule not in {f["rule"] for f in find_runtime_risks(fixed)}


@pytest.mark.parametrize("name", ["01_syntax_unclosed_paren", "02_syntax_missing_indent"])
def test_syntax_fixes(name):
    code = open(f"samples/extra_samples/{name}.py", encoding="utf-8").read()
    fixed, fixes = apply_rule_based_fixes(code, [])
    assert fixes and not check_syntax(fixed)


def test_missing_colon_fix_on_golden_broken():
    fixed, fixes = apply_rule_based_fixes(GOLDEN_BROKEN, [])
    assert "def divide(a, b):" in fixed and not check_syntax(fixed)


def test_eval_and_secret_fixes_add_imports_once():
    code = '"""doc"""\nimport os\n\npassword = "x"\n\ndef f(s):\n    return eval(s)\n'
    fixed, fixes = apply_rule_based_fixes(code, findings_for("B307", "B105"))
    assert fixed.count("import os") == 1 and "import ast" in fixed and fixed.startswith('"""doc"""')
    assert 'os.environ.get("PASSWORD", "")' in fixed and "ast.literal_eval(s)" in fixed
    assert not check_syntax(fixed)


def test_mutable_default_after_docstring_keeps_docstring_first():
    code = 'def f(x, acc=[]):\n    """Doc."""\n    acc.append(x)\n    return acc\n'
    fixed, _ = apply_rule_based_fixes(code, findings_for("mutable-default"))
    tree = ast.parse(fixed)
    assert ast.get_docstring(tree.body[0]) == "Doc."
    namespace = {}
    exec(fixed, namespace)
    assert namespace["f"](1) == [1] and namespace["f"](2) == [2]  # bug is really fixed


def test_unfixable_syntax_returns_original():
    code = "def f(:\n    pass\n"
    assert apply_rule_based_fixes(code, []) == (code, [])


def test_rule_based_agent_on_golden():
    result = improvement_agent.run(analyse(GOLDEN))
    imp = result["improvement"]
    assert result["status"] == "completed" and imp["changed"] and imp["method"] == "rule-based"
    assert "ast.literal_eval" in imp["improved_code"]
    assert any(m["finding_id"].startswith("ERR") for m in imp["manual"])
    assert imp["diff"].startswith("--- original.py")


def test_llm_improvement_accepted_when_valid(fake_llm):
    improved = ("def calc(numbers):\n    \"\"\"Average.\"\"\"\n    if not numbers:\n        return 0\n"
                "    return sum(numbers) / len(numbers)\n\n\ndef divide(a, b):\n    return a / b if b else None\n\n\n"
                "def run(user_input):\n    return user_input\n")
    fake_llm(lambda p: {"improved_code": improved, "summary": "Fixed it.",
                        "changes": [{"finding_id": "ERR-001", "explanation": "Loop covers all items."}]}
             if "Rewrite" in p else {"findings": []})
    result = improvement_agent.run(analyse(GOLDEN, use_llm=True))
    imp = result["improvement"]
    assert imp["method"] == "llm" and imp["improved_code"] == improved
    assert imp["verification"]["after"]["logic_runtime_risks"] < imp["verification"]["before"]["logic_runtime_risks"]


@pytest.mark.parametrize("bad", ["def calc(:\n  pass", "def other():\n    return 1\n"])
def test_bad_llm_code_is_rejected_and_rules_used(fake_llm, bad):
    fake_llm(lambda p: {"improved_code": bad, "summary": "", "changes": []} if "Rewrite" in p else {"findings": []})
    result = improvement_agent.run(analyse(GOLDEN, use_llm=True))
    assert result["improvement"]["method"] == "rule-based"
    assert result["meta"]["warnings"]
