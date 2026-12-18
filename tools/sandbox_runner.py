"""Executes ONE test case inside an isolated child process.   [standalone: no project imports]

Called by tools/sandbox.py as:  python -I sandbox_runner.py spec.json result.json
The student's code is read from ./submission.py in the sandbox folder.

Safety layers (best effort, see README):
  * runs in a throw-away temp folder with a minimal environment
  * CPU / memory / file-size limits (Linux and macOS)
  * network, subprocess, shell and file deletion calls are blocked
  * writes outside the sandbox folder are blocked
  * the parent process enforces a wall-clock timeout
"""
import ast
import builtins
import contextlib
import io
import json
import math
import os
import sys
import traceback

MAX_OUTPUT = 20000


class LimitedIO(io.StringIO):
    """StringIO that silently stops growing after MAX_OUTPUT characters."""

    def write(self, text):
        if self.tell() < MAX_OUTPUT:
            return super().write(text[: MAX_OUTPUT - self.tell()])
        return len(text)


def apply_limits():
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
        resource.setrlimit(resource.RLIMIT_FSIZE, (1_000_000, 1_000_000))
        try:
            resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
        except (ValueError, OSError):
            pass
    except ImportError:  # Windows: only the wall-clock timeout applies
        pass


def block_dangerous_calls():
    sandbox_dir = os.path.realpath(os.getcwd())

    def deny(*_args, **_kwargs):
        raise PermissionError("Blocked by the sandbox: this operation is not allowed in test runs.")

    import socket
    import subprocess
    import shutil

    class DeniedSocket:
        def __init__(self, *_a, **_k):
            deny()

    socket.socket = DeniedSocket
    socket.create_connection = deny
    socket.getaddrinfo = deny
    subprocess.Popen = deny
    for name in ("system", "popen", "fork", "forkpty", "execv", "execve", "execvp", "execl",
                 "execlp", "spawnl", "spawnv", "remove", "unlink", "rmdir", "removedirs",
                 "rename", "replace", "kill", "killpg"):
        if hasattr(os, name):
            setattr(os, name, deny)
    shutil.rmtree = deny
    shutil.move = deny

    real_open = builtins.open

    def guarded_open(file, mode="r", *args, **kwargs):
        if isinstance(file, (str, bytes, os.PathLike)) and any(c in mode for c in "wax+"):
            if not os.path.realpath(file).startswith(sandbox_dir):
                raise PermissionError("Blocked by the sandbox: writing outside the sandbox folder.")
        return real_open(file, mode, *args, **kwargs)

    builtins.open = guarded_open


def values_equal(actual, expected):
    if isinstance(actual, bool) or isinstance(expected, bool):
        return type(actual) is type(expected) and actual == expected
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-9)
    if isinstance(actual, (list, tuple)) and isinstance(expected, (list, tuple)):
        return len(actual) == len(expected) and all(values_equal(a, b) for a, b in zip(actual, expected))
    if isinstance(actual, dict) and isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(values_equal(actual[k], expected[k]) for k in actual)
    return actual == expected


def error_info(exc):
    line = None
    for frame in traceback.extract_tb(exc.__traceback__):
        if frame.filename == "submission.py":
            line = frame.lineno
    return {"type": type(exc).__name__, "message": str(exc)[:300], "line": line}


def short(value, limit=300):
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "..."


def normalise_text(text):
    return "\n".join(line.rstrip() for line in text.strip().splitlines())


def run_case(spec):
    with open("submission.py", encoding="utf-8") as handle:
        source = handle.read()
    is_program = spec.get("kind") == "program"
    namespace = {"__name__": "__main__" if is_program else "submission",
                 "__file__": "submission.py", "__builtins__": builtins}
    sys.stdin = io.StringIO(spec.get("stdin") or "")
    out, err = LimitedIO(), LimitedIO()
    result = {"status": "passed", "actual": None, "message": "", "stdout": "", "module_error": None}

    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            exec(compile(source, "submission.py", "exec"), namespace)
        except SystemExit as exc:
            if exc.code not in (None, 0):
                result["module_error"] = {"type": "SystemExit", "message": str(exc.code), "line": None}
        except BaseException as exc:  # noqa: BLE001
            result["module_error"] = error_info(exc)

        if is_program:
            _check_program(spec, result, out)
        else:
            _check_call(spec, result, namespace)
    result["stdout"] = out.getvalue()[:2000]
    return result


def _check_program(spec, result, out):
    error = result["module_error"]
    if error:
        result["status"] = "error"
        where = f" on line {error['line']}" if error["line"] else ""
        result["message"] = f"Program crashed with {error['type']}{where}: {error['message']}"
        return
    expected = spec.get("expected_stdout")
    if expected is not None and normalise_text(out.getvalue()) != normalise_text(expected):
        result["status"] = "failed"
        result["actual"] = short(normalise_text(out.getvalue()))
        result["message"] = f"Output differs. Expected {short(normalise_text(expected))}."


def _check_call(spec, result, namespace):
    expected_exception = spec.get("expect_exception")
    try:
        actual = eval(compile(spec["call"], "<test>", "eval"), namespace)  # noqa: S307
    except NameError as exc:
        result["status"] = "error"
        note = ""
        if result["module_error"]:
            note = (f" (the program stopped early with {result['module_error']['type']} "
                    f"on line {result['module_error']['line']})")
        result["message"] = f"Function not available: {exc}{note}"
        return
    except BaseException as exc:  # noqa: BLE001
        info = error_info(exc)
        names = {cls.__name__ for cls in type(exc).__mro__}
        if expected_exception and expected_exception in names:
            return
        result["status"] = "error"
        where = f" (line {info['line']})" if info["line"] else ""
        result["message"] = f"Raised {info['type']}: {info['message']}{where}"
        return

    result["actual"] = short(actual)
    if expected_exception:
        result["status"] = "failed"
        result["message"] = f"Expected {expected_exception} but the call returned {short(actual)}."
    elif spec.get("expected_repr") is not None:
        if repr(actual) != spec["expected_repr"]:
            result["status"] = "failed"
            result["message"] = f"Expected {spec['expected_repr']}, got {short(actual)}."
    elif spec.get("expected_literal") is not None:
        expected = ast.literal_eval(spec["expected_literal"])
        if not values_equal(actual, expected):
            result["status"] = "failed"
            result["message"] = f"Expected {short(expected)}, got {short(actual)}."


def main():
    spec_path, result_path = sys.argv[1], sys.argv[2]
    with open(spec_path, encoding="utf-8") as handle:
        spec = json.load(handle)
    real_stdout = sys.stdout
    apply_limits()
    block_dangerous_calls()
    try:
        result = run_case(spec)
    except BaseException as exc:  # noqa: BLE001
        result = {"status": "error", "actual": None, "stdout": "", "module_error": None,
                  "message": f"Runner error: {type(exc).__name__}: {exc}"}
    sys.stdout = real_stdout
    with open(result_path, "w", encoding="utf-8") as handle:
        json.dump(result, handle)


if __name__ == "__main__":
    main()
