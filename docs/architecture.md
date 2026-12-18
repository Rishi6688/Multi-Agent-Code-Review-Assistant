# Architecture

## Components
| Layer | Files |
|---|---|
| UI | `app.py` (Streamlit): submit, live agent progress, 7 result tabs, history, downloads |
| Orchestration | `orchestrator.py`: sequential steps, conditional stop on syntax error, parallel Quality + Security |
| Agents | `agents/*.py`, each exposes `run(state) -> dict` (standard result format) |
| Tools | `tools/*.py`: compile/AST checks, Pylint and Bandit wrappers, auto-fixer, sandbox, test generator, report builder |
| AI | `llm_client.py`: `call_llm(prompt, system, json_mode)` for Gemini or OpenAI |
| Storage | `database.py`: SQLite `reviews` table (full report JSON + summary columns) |

## Shared state keys
| Key | Written by |
|---|---|
| `code`, `language`, `filename`, `use_llm`, `sandbox_mode` | input / Submission Agent |
| `submission_result` | Code Submission Agent |
| `error_findings`, `quality_findings`, `security_findings` | analysis agents (result dict, findings inside `["findings"]`) |
| `improvement_result` | Improvement Agent (`["improvement"]` holds improved code, diff, changes, manual items, verification) |
| `test_results` | Test Agent (`["tests"]`, `["pytest_file"]`, `meta.summary`, `meta.improved_summary`) |
| `report` | Report Agent (final dict; also `markdown` / `html` strings in its result) |

## Standard agent result
`{"agent", "status": completed|failed|skipped, "findings": [...], "error", "meta": {...}}`
Finding: `{"id", "category", "severity", "line", "message", "suggestion", "source", "rule"}`
Ids: `ERR-`, `QUA-`, `SEC-`, `TST-` + 3 digits.

## Failure handling
* Every agent is wrapped by `safe_agent`: an unexpected exception becomes `status: failed`, the crew continues.
* Missing Pylint/Bandit: warning plus built-in fallback checks.
* LLM missing, failing or returning bad JSON: warning, tool results still returned.
* Syntax error: Error agent reports it, Quality/Security/Tests are `skipped`, Improvement tries to repair it.

## Test execution
Each test spec (`tools/test_generator.py`) runs in its own process via `tools/sandbox.py` ->
`tools/sandbox_runner.py`. The program is executed with `__name__ == "submission"` for function tests (so
`if __name__ == "__main__"` blocks are skipped) and as `__main__` for whole-program tests. If top-level code
crashes, functions defined before the crash can still be tested. The same specs are run on the improved code to
show before/after results. A runnable pytest file with the same cases is exported for the student.
