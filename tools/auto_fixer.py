"""Rule-based automatic fixes (work offline, no LLM). Used by the Code Improvement Agent.

Only safe, mechanical fixes are applied. After editing, the result must still compile,
otherwise the original code is returned unchanged.
"""
import ast
import re

from tools.ast_checker import check_syntax

SECRET_NAME = re.compile(r"(passw(or)?d|passwd|pwd|secret|api_?key|token)", re.I)


# ------------------------------------------------------------------ syntax fixes
def _line_end_before_comment(line):
    """Index where a trailing comment starts (or len(line)); naive but fine for student code."""
    in_quote = None
    for index, char in enumerate(line):
        if in_quote:
            if char == in_quote:
                in_quote = None
        elif char in "\"'":
            in_quote = char
        elif char == "#":
            return len(line[:index].rstrip())
    return len(line.rstrip())


def _fix_one_syntax_error(code):
    """Try to repair the first syntax error. Returns (new_code, description) or (None, None)."""
    try:
        compile(code, "<submitted>", "exec")
        return None, None
    except SyntaxError as exc:
        message = (exc.msg or "").lower()
        lines = code.split("\n")
        number = exc.lineno or 0
        if not 1 <= number <= len(lines):
            return None, None
        line = lines[number - 1]

        if "expected ':'" in message:
            end = _line_end_before_comment(line)
            lines[number - 1] = line[:end] + ":" + line[end:]
            return "\n".join(lines), f"Added the missing ':' at the end of line {number}."

        if "was never closed" in message and exc.offset:
            opener = line[exc.offset - 1:exc.offset]
            closer = {"(": ")", "[": "]", "{": "}"}.get(opener)
            if closer:
                end = _line_end_before_comment(line)
                lines[number - 1] = line[:end] + closer + line[end:]
                return "\n".join(lines), f"Closed the '{opener}' opened on line {number}."

        if "expected an indented block" in message:
            base = len(line) - len(line.lstrip())
            index = number - 1
            while index < len(lines) and lines[index].strip() \
                    and len(lines[index]) - len(lines[index].lstrip()) == base:
                lines[index] = "    " + lines[index]
                index += 1
            return "\n".join(lines), f"Indented the block starting on line {number}."

        if "unexpected indent" in message:
            previous = next((lines[i] for i in range(number - 2, -1, -1) if lines[i].strip()), "")
            if previous.rstrip().endswith(":"):
                return None, None
            target = len(previous) - len(previous.lstrip())
            lines[number - 1] = " " * target + line.lstrip()
            return "\n".join(lines), f"Removed the unexpected indentation on line {number}."
    return None, None


def fix_syntax_errors(code, max_rounds=6):
    """Repeatedly repair syntax errors. Returns (code, fixes, still_broken)."""
    fixes = []
    for _ in range(max_rounds):
        new_code, description = _fix_one_syntax_error(code)
        if new_code is None:
            break
        code = new_code
        fixes.append({"rule": "SyntaxError", "description": description})
    return code, fixes, bool(check_syntax(code))


# ------------------------------------------------------------------ edit machinery
def _apply_replacements(lines, replacements):
    """replacements: (lineno, start_byte, end_byte, text); applied right-to-left."""
    for lineno, start, end, text in sorted(replacements, key=lambda r: (r[0], r[1]), reverse=True):
        raw = lines[lineno - 1].encode("utf-8")
        lines[lineno - 1] = (raw[:start] + text.encode("utf-8") + raw[end:]).decode("utf-8")


def _apply_insertions(lines, insertions):
    """insertions: {after_line: [text lines]}; after_line 0 = top of file."""
    for after in sorted(insertions, reverse=True):
        lines[after:after] = insertions[after]


def _import_line(tree):
    """Line after which a new `import` can be inserted (after docstring / __future__)."""
    index = 0
    for position, stmt in enumerate(tree.body):
        is_doc = (position == 0 and isinstance(stmt, ast.Expr)
                  and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str))
        is_future = isinstance(stmt, ast.ImportFrom) and stmt.module == "__future__"
        if is_doc or is_future:
            index = stmt.end_lineno
        else:
            break
    return index


def _has_import(tree, module):
    return any(isinstance(n, ast.Import) and any(a.name == module and not a.asname for a in n.names)
               for n in ast.walk(tree))


# ------------------------------------------------------------------ main entry
def apply_rule_based_fixes(code, findings):
    """Return (new_code, fixes). `fixes` is a list of dicts describing what changed."""
    fixes = []
    if check_syntax(code):
        fixed, fixes, still_broken = fix_syntax_errors(code)
        return (code, []) if still_broken else (fixed, fixes)

    rules = {f.get("rule") for f in findings}
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code, []
    lines = code.split("\n")
    replacements, insertions, needed_imports = [], {}, []

    def note(rule, line, text):
        fixes.append({"rule": rule, "line": line, "description": text})

    for node in ast.walk(tree):
        # --- bare except -> except Exception
        if isinstance(node, ast.ExceptHandler) and node.type is None and "bare-except" in rules:
            new_line = re.sub(r"\bexcept\s*:", "except Exception:", lines[node.lineno - 1], count=1)
            if new_line != lines[node.lineno - 1]:
                lines[node.lineno - 1] = new_line
                note("bare-except", node.lineno, "Changed bare `except:` to `except Exception:`.")

        # --- `x is 5` -> `x == 5`
        elif isinstance(node, ast.Compare) and "is-literal" in rules:
            left = node.left
            for op, right in zip(node.ops, node.comparators):
                if (isinstance(op, (ast.Is, ast.IsNot)) and isinstance(right, ast.Constant)
                        and isinstance(right.value, (int, str, float))
                        and not isinstance(right.value, bool)
                        and left.end_lineno == right.lineno):
                    raw = lines[right.lineno - 1].encode("utf-8")
                    between = raw[left.end_col_offset:right.col_offset].decode("utf-8")
                    if re.fullmatch(r"\s+is(\s+not)?\s+", between):
                        symbol = " != " if isinstance(op, ast.IsNot) else " == "
                        replacements.append((right.lineno, left.end_col_offset,
                                             right.col_offset, symbol))
                        note("is-literal", right.lineno,
                             f"Replaced `is{' not' if isinstance(op, ast.IsNot) else ''}` with "
                             f"`{symbol.strip()}` for a value comparison.")
                left = right

        # --- mutable default argument
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and "mutable-default" in rules:
            _fix_mutable_defaults(code, lines, node, replacements, insertions, note)

        # --- eval() -> ast.literal_eval()
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
              and node.func.id == "eval" and node.func.lineno == node.func.end_lineno
              and rules & {"B307", "eval-used", "W0123"}):
            replacements.append((node.func.lineno, node.func.col_offset, node.func.end_col_offset,
                                 "ast.literal_eval"))
            needed_imports.append("ast")
            note("B307", node.func.lineno,
                 "Replaced eval() with ast.literal_eval() (works for literals only; "
                 "use explicit parsing if you need arithmetic).")

        # --- hard-coded secret -> environment variable
        elif (isinstance(node, ast.Assign) and len(node.targets) == 1
              and isinstance(node.targets[0], ast.Name) and SECRET_NAME.search(node.targets[0].id)
              and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
              and node.value.lineno == node.value.end_lineno
              and rules & {"B105", "B106", "B107", "hardcoded-secret"}):
            name = node.targets[0].id
            replacements.append((node.value.lineno, node.value.col_offset, node.value.end_col_offset,
                                 f'os.environ.get("{name.upper()}", "")'))
            needed_imports.append("os")
            note("B105", node.lineno,
                 f"Moved the secret in '{name}' out of the code: it is now read from the "
                 f"environment variable {name.upper()}.")

    if not fixes:
        return code, []

    _apply_replacements(lines, replacements)
    import_lines = [f"import {m}" for m in dict.fromkeys(needed_imports) if not _has_import(tree, m)]
    if import_lines:
        position = _import_line(tree)
        following = lines[position] if position < len(lines) else ""
        if following.strip() and not following.startswith(("import ", "from ")):
            import_lines.append("")  # keep a blank line between imports and code
        insertions.setdefault(position, [])[0:0] = import_lines
    _apply_insertions(lines, insertions)
    new_code = "\n".join(lines)
    if check_syntax(new_code):  # never return code that no longer compiles
        return code, []
    return new_code, fixes


def _fix_mutable_defaults(code, lines, node, replacements, insertions, note):
    first = node.body[0]
    if first.lineno == node.lineno:  # one-line function: skip
        return
    positional = node.args.posonlyargs + node.args.args
    pairs = list(zip(positional[len(positional) - len(node.args.defaults):], node.args.defaults))
    pairs += [(a, d) for a, d in zip(node.args.kwonlyargs, node.args.kw_defaults) if d is not None]
    guards = []
    for arg, default in pairs:
        if isinstance(default, (ast.List, ast.Dict, ast.Set)) and default.lineno == default.end_lineno:
            original = ast.get_source_segment(code, default)
            replacements.append((default.lineno, default.col_offset, default.end_col_offset, "None"))
            guards.append((arg.arg, original))
    if not guards:
        return
    is_doc = (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
              and isinstance(first.value.value, str))
    after = first.end_lineno if is_doc else first.lineno - 1
    anchor = node.body[1] if is_doc and len(node.body) > 1 else first
    indent = re.match(r"\s*", lines[anchor.lineno - 1]).group()
    step = "\t" if indent.startswith("\t") else "    "
    block = insertions.setdefault(after, [])
    for name, original in guards:
        block += [f"{indent}if {name} is None:", f"{indent}{step}{name} = {original}"]
        note("mutable-default", node.lineno,
             f"Changed the default of '{name}' to None and create it inside '{node.name}'.")
