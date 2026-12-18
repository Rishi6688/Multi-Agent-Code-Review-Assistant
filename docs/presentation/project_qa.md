# Whole-project viva questions and answers

**1. Why multiple agents instead of one prompt?**
Each agent has one job, its own tools and its own failure handling. The Error agent can stop the pipeline on a
syntax error, Quality and Security run in parallel, and a failure in one agent never crashes the review.

**2. Which framework do you use for orchestration?**
A small custom orchestrator (`orchestrator.py`) with a shared state dict. The brief suggests CrewAI or AutoGen;
we kept the same concepts (role-based agents, shared context, conditional and parallel flow) without the heavy
dependency, so the project installs quickly and runs without an API key.

**3. How do you stop the AI from inventing problems?**
Tools run first; the AI is told what they found and must not repeat it; output must be valid JSON; line numbers
are validated; duplicates are removed with tool findings winning; every finding shows its source; AI-written code
is accepted only if it compiles and keeps all function names; AI test expectations are labelled and verified by
actually running the code.

**4. How do you run student code safely?**
Never inside the web app. Each test case runs in a separate process in a temp folder with a timeout, CPU/memory
limits and blocked network, shell and file deletion. Optional Docker mode (`--network none --read-only`) gives
stronger isolation. We state clearly that the default sandbox is best-effort.

**5. How are tests generated when there is no API key?**
From the code itself: typical and edge inputs for every public function (empty list, zero, negative numbers),
docstring examples (`>>> f(2)` / `4`) as real expected values, and whole-program runs with sample stdin. These check
robustness; real expected values need the docstring examples or the AI.

**6. How does the Improvement agent work?**
The AI rewrites the code if available; the answer is validated. Otherwise safe rule-based fixes are applied (missing
colon/bracket/indent, bare except, `is` with literals, mutable default arguments, eval, hard-coded secrets). The
result is re-measured (Pylint/Bandit/AST issue counts before vs after) and re-tested with the same test cases.

**7. How is the score calculated?**
100 minus weighted penalties: high 12, medium 6, low 2 for errors and security; quality issues capped at 20 points;
6 points per failing test (cap 30). It is indicative only, not a grade.

**8. What are the main limitations?**
Python only, logic bugs are hard to detect statically, AST rules are heuristics, AI can be wrong, the sandbox is not
a hard security boundary, and the security scan is basic. See `docs/limitations.md`.

**9. How would you extend it?**
More languages (each needs its own linter and runner), a teacher dashboard over the SQLite history, plagiarism checks,
CrewAI/AutoGen as orchestrator, and a Docker-only sandbox for deployment.
