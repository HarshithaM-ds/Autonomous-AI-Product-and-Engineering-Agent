"""Isolated per-case copy of the sandbox: read, patch, test, and publish a fix."""
import base64
import difflib
import os
import shutil
import subprocess
import sys
import time

import httpx

from . import config


def path(case_id: int):
    target = config.DATA / f"case_{case_id}"
    if not target.exists():
        shutil.copytree(config.DATA / "live", target, ignore=shutil.ignore_patterns("__pycache__"))
    return target


def safe(case_id: int, name: str):
    root = path(case_id).resolve()
    file = (root / name).resolve()
    if not file.is_relative_to(root) or not file.is_file():
        raise ValueError(f"No such file in the sandbox: {name}")
    return file


def list_files(case_id: int) -> str:
    root = path(case_id)
    return "\n".join(sorted(str(p.relative_to(root)) for p in root.rglob("*")
                            if p.is_file() and p.suffix in {".py", ".md", ".log"}))


def apply_patch(case_id: int, name: str, old: str, new: str) -> str:
    if not name.startswith("app/"):
        raise ValueError("Only files under app/ may be patched; tests are read-only.")
    file = safe(case_id, name)
    text = file.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise ValueError("old_text must occur exactly once. Read the file again.")
    file.write_text(text.replace(old, new), encoding="utf-8")
    return "patched"


def run_tests(case_id: int) -> tuple[bool, str]:
    # The model's patch is executed here, so secrets are not passed to the process.
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT") if k in os.environ}  # SYSTEMROOT: Windows
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"],
                           cwd=path(case_id), capture_output=True, text=True, timeout=60, env=env)
    except subprocess.TimeoutExpired:
        return False, "tests timed out"
    return p.returncode == 0, (p.stdout + p.stderr)[-2000:]


def changed_files(case_id: int) -> list[str]:
    root, live = path(case_id), config.DATA / "live"
    return [str(p.relative_to(root)).replace("\\", "/") for p in sorted((root / "app").rglob("*.py"))
            if p.read_text() != (live / p.relative_to(root)).read_text()]


def diff(case_id: int) -> str:
    out = []
    for name in changed_files(case_id):
        a = (config.DATA / "live" / name).read_text().splitlines(keepends=True)
        b = (path(case_id) / name).read_text().splitlines(keepends=True)
        out.extend(difflib.unified_diff(a, b, f"a/sandbox/{name}", f"b/sandbox/{name}"))
    return "".join(out)


def deploy(case_id: int):
    """Stands in for 'merge and release'. Only reachable through a human approval."""
    for name in changed_files(case_id):
        shutil.copy(path(case_id) / name, config.DATA / "live" / name)


def open_github_pr(case_id: int, title: str, body: str) -> str:
    """Creates a branch and PR if GITHUB_TOKEN and GITHUB_REPO are set."""
    token, repo = os.getenv("GITHUB_TOKEN"), os.getenv("GITHUB_REPO")
    if not token or not repo:
        return "local diff (GitHub not configured)"
    api = f"https://api.github.com/repos/{repo}"
    with httpx.Client(headers={"Authorization": f"Bearer {token}"}, timeout=30) as gh:
        base = gh.get(f"{api}/git/ref/heads/main").raise_for_status().json()["object"]["sha"]
        branch = f"casefile/case-{case_id}-{int(time.time())}"
        gh.post(f"{api}/git/refs", json={"ref": f"refs/heads/{branch}", "sha": base}).raise_for_status()
        for name in changed_files(case_id):
            url = f"{api}/contents/sandbox/{name}"
            sha = gh.get(url, params={"ref": branch}).raise_for_status().json()["sha"]
            raw = (path(case_id) / name).read_bytes().replace(b"\r\n", b"\n")
            content = base64.b64encode(raw).decode()
            gh.put(url, json={"message": f"fix: {title}", "content": content, "sha": sha,
                              "branch": branch}).raise_for_status()
        pr = gh.post(f"{api}/pulls", json={"title": title, "body": body, "head": branch, "base": "main"})
        return pr.raise_for_status().json()["html_url"]
