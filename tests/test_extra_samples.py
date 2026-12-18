"""Runs the deterministic checks (compile + AST) over 10 varied student programs.
Pylint/Bandit expectations are listed for manual checking with run_member2_demo.py."""
from pathlib import Path

from tools.ast_checker import check_syntax, find_runtime_risks

EXTRA = Path(__file__).resolve().parent.parent / "samples" / "extra_samples"

# file -> (has_syntax_error, expected AST rules, expected Bandit ids [manual])
MANIFEST = {
    "01_syntax_unclosed_paren.py": (True, set(), []),
    "02_syntax_missing_indent.py": (True, set(), []),
    "03_mutable_default.py": (False, {"mutable-default"}, []),
    "04_bare_except.py": (False, {"bare-except"}, []),
    "05_division_by_zero_literal.py": (False, {"div-by-zero-literal"}, []),
    "06_average_empty_list.py": (False, {"div-by-zero-risk"}, []),
    "07_off_by_one.py": (False, {"range-skips-first"}, []),
    "08_security_hardcoded_and_shell.py": (False, set(), ["B105", "B605"]),
    "09_clean_program.py": (False, set(), []),
    "10_is_literal.py": (False, {"is-literal"}, []),
}


def test_manifest_covers_all_files():
    assert {p.name for p in EXTRA.glob("*.py")} == set(MANIFEST)


def test_all_extra_samples():
    for name, (syntax_error, rules, _bandit) in MANIFEST.items():
        code = (EXTRA / name).read_text()
        syntax = check_syntax(code)
        assert bool(syntax) == syntax_error, name
        found = {f["rule"] for f in find_runtime_risks(code)}
        assert found == rules, f"{name}: expected {rules}, got {found}"
