# Analysis agent specifications  [M2]

All three agents expose `run(state) -> dict`.
Input: `state["code"]`, optional `state["use_llm"]` (default True).
Output (standard format): `{"agent", "status": completed|failed|skipped, "findings": [...], "error", "meta"}`.
Finding: `{"id", "category", "severity", "line", "message", "suggestion", "source", "rule"}`.

## 1. Code Error Detection Agent (`agents/error_agent.py`)
| Item | Details |
|---|---|
| Purpose | Find syntax errors, runtime risks and logic mistakes |
| Input | `code` |
| Tools | `compile()`, `ast` risk visitor, Pylint (errors only), LLM |
| Steps | 1) compile. If it fails, report the syntax error, set `meta.syntax_error = true`, stop. 2) AST risks. 3) Pylint errors. 4) LLM logic review (told what tools found). 5) dedupe, sort, number `ERR-xxx`. |
| Output key | `error_findings` |
| Decision it makes | Whether deeper analysis is possible (syntax error means the orchestrator skips Quality and Security) |
| Example (golden sample) | `ERR-001 medium line 3: Loop uses range(1, len(...)), which skips the first element` source `ast` |

## 2. Code Quality Agent (`agents/quality_agent.py`)
| Item | Details |
|---|---|
| Purpose | Check readability, naming, docstrings and standards |
| Input | `code` |
| Tools | Pylint (conventions, refactor, warnings), built-in short-name check, LLM (are names meaningful?) |
| Steps | 1) skip if syntax error. 2) Pylint. 3) LLM naming/structure review. 4) dedupe, number `QUA-xxx`. |
| Output key | `quality_findings` |
| Example | `QUA-002 low line 1: Argument name 'l' is not descriptive.` (source `builtin`), suggestion: use a descriptive name such as `numbers` |

## 3. Security Analysis Agent (`agents/security_agent.py`)
| Item | Details |
|---|---|
| Purpose | Find unsafe coding patterns and explain the risk |
| Input | `code` |
| Tools | Bandit, LLM (extra risks, plain-language explanation) |
| Steps | 1) skip if syntax error. 2) Bandit. 3) LLM adds missed risks. 4) dedupe, number `SEC-xxx`. |
| Output key | `security_findings` |
| Example | `SEC-001 medium line 12: Use of possibly insecure function - consider using safer ast.literal_eval. [B307]`, suggestion: never `eval()` user input |

## Parallel flow
```
code -> Error Agent --syntax error?--yes--> report only syntax error
              |no
              +--> Quality Agent  \
              +--> Security Agent  > run in parallel -> findings -> Improvement Agent (M3)
```

## Failure handling
| Situation | Behaviour |
|---|---|
| Pylint/Bandit missing | warning in `meta.warnings`; built-in fallback checks (`tools/fallback_checks.py`) are used instead |
| LLM unavailable or bad JSON | warning; tool findings still returned |
| No tool ran at all | `status: failed` with the reason |
| Unexpected exception | caught; `status: failed`, workflow continues |

## Severity mapping
Pylint error/fatal=high, warning=medium, convention/refactor=low. Bandit HIGH/MEDIUM/LOW map directly. Syntax errors are always high.
