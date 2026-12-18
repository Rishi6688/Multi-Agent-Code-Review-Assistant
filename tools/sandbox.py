"""Secure-ish code execution sandbox.

Every test case runs in its own throw-away child process (so one infinite loop cannot ruin the
other tests). Modes (config.SANDBOX_MODE):
  subprocess - temp folder, minimal environment, resource limits, blocked network/shell/file deletion,
               wall-clock timeout. Good enough for a college demo, NOT a hard security boundary.
  docker     - same runner inside `docker run --network none --read-only --memory ...`.
               Much stronger isolation. Needs Docker installed; falls back to subprocess if missing.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

import config

RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sandbox_runner.py")


def docker_available():
    return shutil.which("docker") is not None


def effective_mode(requested=None):
    mode = (requested or config.SANDBOX_MODE).lower()
    if mode == "docker" and not docker_available():
        return "subprocess"
    return mode if mode in ("subprocess", "docker") else "subprocess"


def _minimal_env():
    env = {"PATH": os.environ.get("PATH", ""), "PYTHONIOENCODING": "utf-8"}
    for key in ("SYSTEMROOT", "TEMP", "TMP"):  # needed by Python on Windows
        if key in os.environ:
            env[key] = os.environ[key]
    return env


def _command(mode, folder):
    if mode == "docker":
        return ["docker", "run", "--rm", "--network", "none", "--memory", f"{config.SANDBOX_MEMORY_MB}m",
                "--cpus", "0.5", "--pids-limit", "64", "--read-only", "--tmpfs", "/tmp",
                "-v", f"{folder}:/sandbox", "-w", "/sandbox", config.DOCKER_IMAGE,
                "python", "-I", "sandbox_runner.py", "spec.json", "result.json"]
    return [sys.executable, "-I", "sandbox_runner.py", "spec.json", "result.json"]


def run_specs(code, specs, mode=None):
    """Run each test spec against `code`. Returns a list of result dicts (same order as specs)."""
    mode = effective_mode(mode)
    results = []
    with tempfile.TemporaryDirectory(prefix="review_sandbox_") as folder:
        with open(os.path.join(folder, "submission.py"), "w", encoding="utf-8") as handle:
            handle.write(code)
        shutil.copy(RUNNER, os.path.join(folder, "sandbox_runner.py"))
        for spec in specs:
            results.append(_run_one(folder, spec, mode))
    return results


def _run_one(folder, spec, mode):
    spec_path = os.path.join(folder, "spec.json")
    result_path = os.path.join(folder, "result.json")
    if os.path.exists(result_path):
        os.remove(result_path)
    with open(spec_path, "w", encoding="utf-8") as handle:
        json.dump(spec, handle)

    timeout = config.SANDBOX_TIMEOUT + (15 if mode == "docker" else 0)
    started = time.time()
    try:
        completed = subprocess.run(_command(mode, folder), cwd=folder, env=_minimal_env(),
                                   capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "actual": None, "stdout": "", "module_error": None,
                "message": f"Stopped after {config.SANDBOX_TIMEOUT}s. Possible infinite loop or "
                           "waiting for input.", "duration_s": round(time.time() - started, 2)}
    except OSError as exc:
        return {"status": "error", "actual": None, "stdout": "", "module_error": None,
                "message": f"Sandbox could not start: {exc}", "duration_s": 0}

    duration = round(time.time() - started, 2)
    if os.path.exists(result_path):
        with open(result_path, encoding="utf-8") as handle:
            result = json.load(handle)
        result["duration_s"] = duration
        return result
    reason = (completed.stderr or "").strip().splitlines()
    return {"status": "error", "actual": None, "stdout": "", "module_error": None,
            "message": "The program was stopped by the sandbox (limit exceeded or forced exit)."
                       + (f" {reason[-1][:150]}" if reason else ""), "duration_s": duration}
