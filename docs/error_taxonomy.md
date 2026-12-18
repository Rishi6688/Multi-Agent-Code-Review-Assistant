# Error taxonomy  [M2]

| Category | Definition | Example | Who detects it | Reliability |
|---|---|---|---|---|
| Syntax | Code cannot be parsed | Missing `:` after `def` | `compile()` / `ast` | Exact (100%) |
| Runtime | Crashes while running | `10 / 0`, `IndexError`, `NameError` | AST patterns, Pylint errors, LLM | Partial: patterns only |
| Logical | Runs, but gives wrong results | `range(1, len(x))` skips item 0 | AST heuristics, LLM, then verified by Pytest | Low without tests |
| Quality / style | Hard to read or non-standard | Name `l`, no docstring | Pylint, LLM (is the name meaningful?) | High for rules, medium for "meaningful" |
| Security | Unsafe pattern | `eval(user_input)`, hardcoded password | Bandit, LLM | High for known patterns |

## Examples from the golden sample (`samples/golden_sample*.py`)

| # | Issue | Line | Category | Source |
|---|---|---|---|---|
| 1 | Missing `:` (broken version only) | 8 | Syntax | compile |
| 2 | Loop skips first element | 3 | Logical | ast heuristic (+ LLM) |
| 3 | `len(l)` can be 0 | 5 | Runtime | ast (+ LLM) |
| 4 | `divide(10, 0)` | 9 / 16 | Runtime | ast (+ LLM) |
| 5 | Names `l`, `t`, `a`, `b` | 1-2, 8 | Quality | built-in short-name check (Pylint's default rules accept them) |
| 6 | No docstrings | 1, 8, 11 | Quality | Pylint |
| 7 | `eval()` on user input | 12 | Security | Bandit (B307), Pylint (W0123) |
