"""Builds test-case specs from a program: offline heuristics, docstring examples and LLM output.

A spec is a plain dict, so it can be sent to the sandbox as JSON:
  {"id", "kind": "call"|"program", "description", "category", "source": "auto"|"doctest"|"llm",
   "call", "expected_literal", "expected_repr", "expect_exception",      # kind == call
   "stdin", "expected_stdout"}                                           # kind == program
"""
import ast
import doctest
import re

NAME_HINTS_STR = {"s", "text", "string", "word", "name", "msg", "message", "sentence", "line", "path",
                  "filename", "password", "username", "email", "phrase", "char", "ch", "txt", "title"}
NAME_HINTS_FLOAT = {"price", "rate", "amount", "salary", "balance", "weight", "height", "radius",
                    "temp", "temperature", "percent", "cost", "total"}
NAME_HINTS_LIST = {"l", "lst", "nums", "numbers", "arr", "array", "data", "items", "values", "xs",
                   "lines", "words", "elements", "scores", "marks", "matrix", "list"}
NOT_PLURAL = {"class", "status", "address", "process", "pass", "args", "kwargs"}

VALUES = {  # kind -> (typical, edge, negative/other)
    "int": ([10, 2, 3, 4], 0, -3),
    "float": ([2.5, 1.5, 3.5, 4.5], 0.0, -1.5),
    "str": (["hello", "world", "abc", "xyz"], "", None),
    "list": ([[1, 2, 3], [4, 5], [6], [7, 8]], [], None),
    "dict": ([{"a": 1}, {"b": 2}, {"c": 3}, {"d": 4}], {}, None),
    "bool": ([True, False, True, False], False, None),
}


# ---------------------------------------------------------------- code analysis
def _guess_kind(arg, default):
    if arg.annotation is not None:
        text = ast.unparse(arg.annotation).lower()
        for kind in ("bool", "int", "float", "str", "dict", "list", "tuple", "set"):
            if kind in text:
                return "list" if kind in ("tuple", "set") else kind
    if default is not None and isinstance(default, ast.Constant):
        value = default.value
        for kind, py in (("bool", bool), ("int", int), ("float", float), ("str", str)):
            if isinstance(value, py):
                return kind
    name = arg.arg.lower()
    if name in NAME_HINTS_LIST or (name.endswith("s") and len(name) >= 4 and name not in NOT_PLURAL):
        return "list"
    if (name in NAME_HINTS_STR or "name" in name or name.endswith("str")
            or any(hint in name for hint in ("input", "expr", "command", "cmd", "query", "text"))):
        return "str"
    if name in NAME_HINTS_FLOAT:
        return "float"
    return "int"


def _uses_input(node):
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "input"
               for n in ast.walk(node))


def analyze_module(code):
    """Return {"functions": [...], "has_script": bool, "input_calls": int, "tree": ast}."""
    tree = ast.parse(code)
    functions, has_script = [], False
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if isinstance(node, ast.AsyncFunctionDef):
                continue
            positional = node.args.posonlyargs + node.args.args
            offset = len(positional) - len(node.args.defaults)
            required = [(a, None) for a in positional[:offset]]
            params = [{"name": a.arg, "kind": _guess_kind(a, None)} for a, _ in required]
            functions.append({
                "name": node.name, "params": params, "has_optional": bool(node.args.defaults),
                "doc": ast.get_docstring(node) or "", "uses_input": _uses_input(node),
                "private": node.name.startswith("_"), "line": node.lineno,
                "signature": f"{node.name}({ast.unparse(node.args)})"})
        elif isinstance(node, (ast.ClassDef, ast.Import, ast.ImportFrom, ast.Pass)):
            continue
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            if not isinstance(getattr(node, "value", None), (ast.Constant, ast.List, ast.Dict,
                                                              ast.Tuple, ast.Set, type(None))):
                has_script = True
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue  # docstring
        else:
            has_script = True
    input_calls = sum(1 for n in ast.walk(tree)
                      if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "input")
    return {"functions": functions, "has_script": has_script, "input_calls": input_calls}


# ---------------------------------------------------------------- offline specs
def _argument_sets(params):
    """Return [(label, [values])] for one function."""
    if not params:
        return [("typical", [])]
    typical, edge, negative = [], [], []
    for index, param in enumerate(params):
        good, empty, other = VALUES[param["kind"]]
        typical.append(good[index % len(good)])
        edge.append(empty)
        negative.append(other if other is not None else good[index % len(good)])
    sets = [("typical", typical), ("edge", edge)]
    if len(params) > 1:
        sets.append(("edge-last", typical[:-1] + [edge[-1]]))
        sets.append(("edge-first", [edge[0]] + typical[1:]))
    if negative != typical:
        sets.append(("negative", negative))
    return sets


def _call_text(name, values):
    return f"{name}({', '.join(repr(v) for v in values)})"


def generate_offline_specs(code, max_specs=14):
    """Robustness tests (must not crash), doctest examples and whole-program runs."""
    info = analyze_module(code)
    specs, seen = [], set()

    def add(spec):
        key = (spec["kind"], spec.get("call"), spec.get("stdin"))
        if key not in seen and len(specs) < max_specs:
            seen.add(key)
            specs.append(spec)

    testable = [f for f in info["functions"] if not f["private"] and not f["uses_input"]
                and f["name"] != "main"]
    for func in testable:
        # docstring examples (>>> f(1) / 2) give real expected values
        for example in doctest.DocTestParser().get_examples(func["doc"]):
            want = example.want.strip()
            if not want or want.startswith("Traceback"):
                continue
            try:
                node = ast.parse(example.source.strip(), mode="eval")
            except SyntaxError:
                continue
            if isinstance(node.body, ast.Call):
                add({"kind": "call", "description": f"Docstring example: {example.source.strip()} -> {want}",
                     "category": "doctest", "source": "doctest", "call": example.source.strip(),
                     "expected_repr": want})
        for label, values in _argument_sets(func["params"])[:4]:
            call = _call_text(func["name"], values)
            nice = {"typical": "works with normal input", "edge": "handles empty/zero input",
                    "edge-last": "handles an empty/zero last argument",
                    "edge-first": "handles an empty/zero first argument",
                    "negative": "handles negative numbers"}[label]
            add({"kind": "call", "description": f"{call} {nice} (no crash)", "category": label,
                 "source": "auto", "call": call, "check": "no_exception"})

    if info["has_script"] or not testable:
        n = max(info["input_calls"], 0)
        variants = [("runs to completion without crashing", "typical", "\n".join(["5"] * n) + "\n" if n else "")]
        if n:
            variants.append(("handles zero input", "edge", "\n".join(["0"] * n) + "\n"))
            variants.append(("handles invalid (text) input", "invalid", "\n".join(["abc"] * n) + "\n"))
        for text, label, stdin in variants:
            add({"kind": "program", "description": f"Whole program {text}", "category": label,
                 "source": "auto", "stdin": stdin, "expected_stdout": None})
    return specs, info


# ---------------------------------------------------------------- LLM specs
def validate_llm_specs(data, function_names):
    """Keep only well-formed LLM tests that call real functions of the submitted code."""
    specs = []
    if not isinstance(data, dict):
        return specs
    for item in (data.get("tests") or [])[:10]:
        if not isinstance(item, dict):
            continue
        call = str(item.get("call", "")).strip()
        if not call or len(call) > 200 or "\n" in call:
            continue
        try:
            node = ast.parse(call, mode="eval").body
        except SyntaxError:
            continue
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in function_names):
            continue
        spec = {"kind": "call", "description": str(item.get("description") or call)[:150],
                "category": "ai", "source": "llm", "call": call}
        exception = item.get("expect_exception")
        if isinstance(exception, str) and re.fullmatch(r"[A-Za-z_]\w*", exception):
            spec["expect_exception"] = exception
        elif "expected" in item:
            spec["expected_literal"] = repr(item["expected"])
        else:
            continue
        specs.append(spec)
    for item in (data.get("program_tests") or [])[:4]:
        if isinstance(item, dict) and isinstance(item.get("expected_stdout"), str):
            specs.append({"kind": "program", "category": "ai", "source": "llm",
                          "description": str(item.get("description") or "Program output test")[:150],
                          "stdin": str(item.get("stdin") or ""), "expected_stdout": item["expected_stdout"]})
    return specs


# ---------------------------------------------------------------- pytest export
PYTEST_HEADER = '''"""Auto-generated by the Multi-Agent Code Review Assistant.

How to run:  save your program as submission.py in this folder, then run:  pytest -v
Tests marked [AI] have expected values suggested by an AI model; double-check them yourself.
"""
import ast
import math
import subprocess
import sys

import pytest


def _load():
    namespace = {"__name__": "submission", "__file__": "submission.py"}
    with open("submission.py", encoding="utf-8") as handle:
        source = handle.read()
    try:
        exec(compile(source, "submission.py", "exec"), namespace)
    except BaseException:  # keep functions defined before a crash in top-level code
        pass
    return namespace


NS = _load()


def _same(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


def _run_program(stdin):
    return subprocess.run([sys.executable, "submission.py"], input=stdin, capture_output=True,
                          text=True, timeout=10)
'''


def render_pytest_file(specs):
    lines = [PYTEST_HEADER]
    for number, spec in enumerate(specs, start=1):
        slug = re.sub(r"[^a-z0-9]+", "_", spec["description"].lower()).strip("_")[:40]
        tag = " [AI]" if spec["source"] == "llm" else ""
        lines.append(f"\ndef test_{number:02d}_{slug}():\n    \"\"\"{spec['description'][:100]}{tag}\"\"\"")
        if spec["kind"] == "program":
            lines.append(f"    result = _run_program({spec.get('stdin', '')!r})")
            lines.append("    assert result.returncode == 0, result.stderr[-300:]")
            if spec.get("expected_stdout") is not None:
                lines.append(f"    assert result.stdout.strip() == {spec['expected_stdout'].strip()!r}")
            continue
        call = spec["call"]
        if spec.get("expect_exception"):
            lines.append(f"    with pytest.raises({spec['expect_exception']}):")
            lines.append(f"        eval({call!r}, NS)")
        elif spec.get("expected_repr") is not None:
            lines.append(f"    assert repr(eval({call!r}, NS)) == {spec['expected_repr']!r}")
        elif spec.get("expected_literal") is not None:
            lines.append(f"    assert _same(eval({call!r}, NS), ast.literal_eval({spec['expected_literal']!r}))")
        else:
            lines.append(f"    eval({call!r}, NS)  # must not raise")
    return "\n".join(lines) + "\n"
