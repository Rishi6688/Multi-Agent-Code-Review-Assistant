# Tools vs LLM  [M2]

Principle: **tools find facts, the LLM interprets them, tests verify the result.**

| Task | Tool (deterministic) | LLM (reasoning) |
|---|---|---|
| Syntax errors | `compile()` gives exact line and message | Explains the fix in plain words |
| Undefined names, unused variables | Pylint | Not needed |
| Naming and style rules | Pylint | Judges whether a name is *meaningful* |
| Insecure calls | Bandit (severity + confidence) | Explains the risk and a safe alternative; may spot missed patterns |
| Logic bugs | Only simple patterns (AST) | Main detector, verified by Member 3's tests |
| Division by zero | AST flags unchecked divisors | Judges whether the divisor can really be zero |

## Why both?
| | Tools | LLM |
|---|---|---|
| Speed | Fast | Slower, costs API calls |
| Repeatable | Always the same output | May vary between runs |
| False claims | Rare (rule based) | Can hallucinate problems |
| Understands intent | No | Yes |
| Needs internet / key | No | Yes |

## How we control LLM risk
1. Tool findings run first; the LLM is told what was already found (no repeats).
2. The prompt forbids inventing problems and requires line numbers.
3. LLM output must be valid JSON; invalid output is discarded.
4. Duplicates are removed, and tool findings win over LLM findings.
5. Every finding carries `source` (`compile`, `ast`, `pylint`, `bandit`, `llm`), so users see how trustworthy it is.
6. If the LLM is down, the agents still work with tools alone.
