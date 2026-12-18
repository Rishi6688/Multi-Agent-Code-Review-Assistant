# Expected findings on the golden sample  [M2]

Confirmed by our tests (compile + AST, no external tools):

| Version | Agent | Line | Finding | Source |
|---|---|---|---|---|
| broken | Error | 8 | Syntax error: expected ':' | compile |
| valid | Error | 3 | Loop skips first element (possible off-by-one) | ast |
| valid | Error | 5 | Possible ZeroDivisionError (`t / len(l)`) | ast |
| valid | Error | 9 | Possible ZeroDivisionError (`a / b`) | ast |

Confirmed by running `python run_member2_demo.py samples/golden_sample.py --no-llm` (Pylint 4.2.0, Bandit 1.9.4):

| Agent | Line | Finding | Rule / source |
|---|---|---|---|
| Quality | 1 | Missing module docstring | C0114 (pylint) |
| Quality | 1, 8, 11 | Missing function docstring | C0116 (pylint) |
| Quality | 1 | Argument name `l` is not descriptive | short-name (built-in) |
| Quality | 2 | Variable name `t` is not descriptive | short-name (built-in) |
| Quality | 8 | Argument names `a`, `b` are not descriptive | short-name (built-in) |
| Quality | 12 | Use of eval | W0123 (pylint) |
| Security | 12 | Possibly insecure function, use `ast.literal_eval` | B307 (bandit) |

Note: recent Pylint versions accept one-letter names such as `l`, `a`, `b` under their default naming rules, so
the Quality agent adds its own `short-name` check (`tools/fallback_checks.py`) to flag them for students.
`tests/test_analysis_agents.py` checks all of the above automatically.

LLM-only (only appears with an API key; wording will vary): calc/t/l are vague names (Quality), `calc([])` crashes on empty list (Error).
