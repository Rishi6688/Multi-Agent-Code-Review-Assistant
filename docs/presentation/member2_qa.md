# Member 2: expected questions and answers

**1. Why not just ask an LLM to review the code?**
An LLM alone can hallucinate and gives no proof. Our agents run deterministic tools first (compile, AST, Pylint, Bandit), then use the LLM for what tools cannot do: judging intent, meaningful names and logic. Each finding shows its source.

**2. How do you detect syntax errors?**
Python's own `compile()`. It returns the exact line and message, with no guessing. If one exists, we report it and skip the other tools, because they cannot parse broken code.

**3. How do you identify logical errors?**
Honestly, this is the hardest part. We use AST rules for known patterns (e.g. `range(1, len(x))`), the LLM to reason about intent, and Member 3's generated tests to verify. Logic findings are labelled "possible".

**4. What is the difference between static analysis and AI reasoning?**
Static analysis applies fixed rules to code structure: fast, repeatable, no understanding of purpose. AI reasoning understands intent and can explain, but is not guaranteed correct. We combine them.

**5. How do you find security issues?**
Bandit scans for known risky patterns (`eval`, `shell=True`, hardcoded passwords, weak hashes) with severity and confidence. The LLM adds a plain-language explanation and may flag risks Bandit missed.

**6. What if the LLM gives a wrong or invented finding?**
We discard invalid JSON, remove duplicates, never let LLM findings override tool findings, label the source, and keep the LLM prompt strict ("never invent problems"). Tests (Member 3) verify fixes.

**7. What if the LLM or a tool is down?**
Each agent degrades gracefully: warnings go into `meta`, other tools still run, and only if nothing ran does the agent report `failed`.

**8. How do the agents communicate?**
Through a shared state. Each agent reads `code`, writes its findings in the standard format to its own key (`error_findings`, `quality_findings`, `security_findings`). The orchestrator reads `meta.syntax_error` to choose the next step.

**9. Why does an agent skip itself on syntax errors?**
Pylint and Bandit cannot analyse unparsable code, so running them gives noise. Skipping is the decision logic (conditional workflow).

**10. Can Quality and Security run in parallel?**
Yes. They are independent, read-only and use different tools, so the orchestrator can run them in parallel after the Error agent finishes its syntax check.

**11. Which Agentic AI features do your agents show?**
Autonomy (each agent picks and runs its own tools), tool calling (compile, AST, Pylint, Bandit), decision-making (stop or continue on syntax errors), collaboration through shared state, and graceful failure handling.

**12. How is user code kept safe during analysis?**
Our agents never execute the code. They only parse and scan it. Execution happens only in Member 3's sandbox (isolated, no network, limits).

**13. What are the limitations?**
Python only, weak on logic bugs, heuristic AST rules can give false positives, LLM can be wrong, basic security only. (Full list: `docs/limitations.md`.)

**14. How do you test your agents?**
Pytest on the golden sample, 10 extra student programs with known issues, parser tests for Pylint/Bandit output, and LLM failure simulation.

**15. Why Pylint and Bandit specifically?**
Pylint is the standard Python linter (conventions plus real error detection). Bandit is the standard Python security scanner. Both are open source, produce JSON, and run offline.
