# Multi-Agent Code Review Assistant

A web app where a student pastes or uploads a Python program and a small crew of AI agents reviews it like
an engineering team: it finds syntax/logic errors, checks style, scans for security problems, proposes an
improved version, generates and runs test cases in a sandbox, and produces a downloadable report (PDF, HTML,
Markdown, JSON).

It works **with or without an API key**. Without a key, the deterministic tools do the work (compile, AST
rules, Pylint, Bandit, sandboxed tests). With a Gemini or OpenAI key, the AI adds logic review, rewritten
code, test ideas with expected values, and friendly feedback.

## 1. Quick start (VS Code)

Requires Python 3.9 or newer (developed and tested on 3.12).

```bash
# 1. open the project folder in VS Code, then open a terminal (Ctrl + `)
python -m venv .venv

# 2. activate it
#    Windows (PowerShell):   .venv\Scripts\Activate.ps1
#    Windows (cmd):          .venv\Scripts\activate.bat
#    macOS / Linux:          source .venv/bin/activate

# 3. install
pip install -r requirements.txt

# 4. (optional) enable the AI features
#    copy .env.example to .env and paste ONE key (GEMINI_API_KEY or OPENAI_API_KEY)

# 5. run
streamlit run app.py
```

The browser opens at http://localhost:8501. In VS Code choose the `.venv` interpreter
(Ctrl+Shift+P, "Python: Select Interpreter") so the editor and terminal agree.

On Windows PowerShell, if activation is blocked, run
`Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` once in that terminal.

### Try it
Open the **Try a sample** tab and pick `golden_sample.py` (valid code with bugs) or
`golden_sample_broken.py` (syntax error), or any file in `extra_samples/`.

### Command line
```bash
python run_review.py samples/golden_sample.py --no-llm --formats md html pdf json   # full review, files in ./reports
python run_member2_demo.py samples/golden_sample.py --no-llm                        # only the 3 analysis agents
```

### Run the tests
```bash
pytest            # about 65 tests, none of them calls a real AI API
```

## 2. How it maps to the project brief

| Objective | Where it happens |
|---|---|
| Automatic code checking | `orchestrator.py` runs the agents; `app.py` is the Streamlit UI |
| Syntax, logic and common errors | `agents/error_agent.py` (compile, AST rules, Pylint errors, AI logic review) |
| Coding standards | `agents/quality_agent.py` (Pylint, short-name check, AI readability review) |
| Corrections and improvements | `agents/improvement_agent.py` + `tools/auto_fixer.py` |
| Basic security issues | `agents/security_agent.py` (Bandit, AI review) |
| Generate and run test cases | `agents/test_agent.py` + `tools/sandbox.py` (pytest file also exported) |
| Final report | `agents/report_agent.py` + `tools/report_builder.py` |
| Student-friendly web app, history | Streamlit `app.py`, SQLite `database.py` |

## 3. The agents

| Agent | Responsibility | Key tools |
|---|---|---|
| Code Submission Agent | Accepts pasted/uploaded code, cleans it, detects the language, enforces size limits | `tools/language_detect.py` |
| Code Error Detection Agent | Syntax errors (stops the pipeline if found), runtime risks, logic mistakes | `compile()`, `ast`, Pylint (E/F), LLM |
| Code Quality Agent | Readability, naming, docstrings, standards | Pylint (C/R/W), built-in name check, LLM |
| Security Analysis Agent | Unsafe patterns (eval, shell, secrets, weak hashes ...) | Bandit, LLM |
| Code Improvement Agent | Improved version of the code, diff, before/after counts | rule-based fixer, LLM |
| Test Case Generation Agent | Creates tests, runs them on the original and the improved code | sandbox, doctest, LLM |
| Report Generation Agent | Score, summary, next steps; PDF/HTML/Markdown/JSON | `fpdf2`, LLM (summary text only) |

Workflow (agents share one `state` dict; every agent returns the same result format, see
`docs/analysis_agents.md`):

```
code -> Submission -> Error --syntax error?--yes--> Improvement (fix attempt) -> Report
                        |no
                        +--> Quality  \  run in parallel
                        +--> Security /
                              -> Improvement -> Test Case Generation (original + improved code) -> Report
```

Design rule: **tools find facts, the AI interprets them, tests verify the result.** Every finding shows its
`source` (compile, ast, pylint, bandit, builtin, llm). AI findings never override tool findings, invalid AI
output is discarded, and AI-written code is only accepted if it compiles and keeps all function names.
See `docs/tool_vs_llm.md`.

## 4. Project layout

```
app.py                  Streamlit web app (custom styling + .streamlit/config.toml theme)
orchestrator.py         the "crew": runs agents, shares state, parallel Quality + Security
llm_client.py           Gemini / OpenAI over plain HTTPS (call_llm)
config.py, .env.example settings (limits, sandbox mode, API keys)
database.py             SQLite review history
run_review.py           command-line full review
run_member2_demo.py     command-line run of the Error / Quality / Security agents
agents/                 the 7 agents
tools/                  ast_checker, external_tools (Pylint/Bandit), auto_fixer, sandbox,
                        test_generator, report_builder, language_detect, fallback_checks, finding_utils
samples/                golden samples + 10 extra student programs with known problems
tests/                  pytest suite
docs/                   agent specs, error taxonomy, tool-vs-LLM, limitations, architecture, viva Q&A
```

## 5. The sandbox (please read before the demo)

Student code is **never executed inside the web app**. Test cases run in a separate throw-away process
(`tools/sandbox_runner.py`) with: temp folder, minimal environment, 5 s wall-clock timeout per test, CPU/memory/
file-size limits (Linux/macOS), and blocked network, subprocess/shell calls, file deletion and writes outside
the sandbox folder. One infinite loop cannot affect the other tests.

This is a **best-effort** sandbox suitable for a college project, not a hard security boundary. For stronger
isolation set `SANDBOX_MODE=docker` in `.env` (needs Docker; runs with `--network none --read-only` and memory/
CPU limits). Docker mode could not be tested in the build environment, so try it once before relying on it.

## 6. Technology choices and honest notes

| Brief suggests | This project uses | Note |
|---|---|---|
| Streamlit, Python, SQLite, Pytest | same | |
| OpenAI API / Gemini | both, via plain HTTPS | Chosen with `LLM_PROVIDER` or whichever key is set |
| CrewAI or AutoGen | a small custom orchestrator (`orchestrator.py`) | Same crew idea (specialised agents, shared state, parallel step, conditional flow) without a heavy dependency. Be ready to say this in the viva; the agent `run(state)` interface makes porting to CrewAI tasks straightforward |
| Pylint / Flake8 | Pylint (+ built-in checks) | Flake8 not used |
| Bandit | Bandit (+ built-in fallback) | |
| Secure execution sandbox | process sandbox, optional Docker | see section 5 |

Things that were verified: all agents, sandbox, reports, database and the Streamlit pages run end to end
offline (tests + a headless UI run). Things that could **not** be verified in the build environment: calls to the
live Gemini/OpenAI APIs (request/response handling is unit-tested with mocked HTTP; check your key with a quick
run before the demo), and Docker mode.

Limitations (details in `docs/limitations.md`): Python only; logic bugs are the weakest area; AST rules are
heuristics (false positives possible); AI output is advisory; without an AI model the automatic tests only check
robustness (no crash on typical/edge inputs) and docstring examples; the score is indicative, not a grade.

## 7. Troubleshooting

| Problem | Fix |
|---|---|
| `streamlit` not found | activate the venv, run `pip install -r requirements.txt` |
| "Pylint is not installed" warning | `pip install pylint bandit` (the app still works with built-in checks) |
| AI features greyed out | no key found: create `.env` from `.env.example`, restart Streamlit |
| "LLM unavailable: ... 429" | free-tier rate limit; wait a minute or untick "Use AI model" |
| PDF button says to install fpdf2 | `pip install fpdf2` |
| Tests marked `error` with "Blocked by the sandbox" | the program used network/shell/delete; this is intentional |
