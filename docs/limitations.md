# Limitations and assumptions  [M2]

## Limitations
1. **Python only.** Other languages are detected but not analysed.
2. **Logic bugs are the weakest area.** Tools cannot know what the program is *supposed* to do; the LLM can guess wrongly. Findings are labelled "possible".
3. **LLM can hallucinate or miss issues.** It is constrained (JSON output, no repeats, tool-first), but its output is advisory.
4. **AST rules are heuristics.** `range(1, len(x))` may be intentional; an unchecked divisor may never be zero. Expect some false positives.
5. **Static analysis does not execute the code**, so data-dependent crashes can be missed. Execution happens only in Member 3's sandbox.
6. **Syntax errors stop deeper analysis.** Pylint and Bandit cannot read unparsable code, so only the syntax error is reported first; fix it, then resubmit.
7. **Bandit and Pylint have known false positives** (e.g. `random` flagged in a game).
8. **Import errors are ignored**, because the student's libraries are not installed on our server.
9. **Size limit** (planned 300 lines) and a 30-second tool timeout.
10. **Security scan is basic**, not a replacement for a professional audit.
11. **The test sandbox is best-effort** (temp folder, time/memory limits, blocked network/shell/file deletion). Use `SANDBOX_MODE=docker` for stronger isolation.
12. **Automatic tests without an AI model only check robustness** (no crash on typical/edge inputs) plus docstring examples; they cannot know the intended output.

## Assumptions
- Submitted code is a single Python file, written for Python 3.
- Students use the report as guidance, not as a grade.
- The orchestrator (Member 1) provides `state["code"]` and a working `call_llm`.
