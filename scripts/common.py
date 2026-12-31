"""Shared preview formats. No package code is executed in the publisher."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
REPO = "leahana/AEAssist-Preview"
UPSTREAM = "AEAssistDev/AEAssist"
SOURCES = {"leahana": "leahana/AEAssist", "upstream": UPSTREAM}
WEB = f"https://github.com/{REPO}"
RAW = f"https://raw.githubusercontent.com/{REPO}/channels"
JOB = r"[A-Z][A-Za-z0-9]{0,40}AI"
TAG = r"preview-[1-9]\d{0,19}-[1-9]\d{0,3}"
SHA = r"[a-f0-9]{40}"
HASH = r"[a-f0-9]{64}"
VERSION = r"(?:0|[1-9]\d{0,4})(?:\.(?:0|[1-9]\d{0,4})){2}"
DALAMUD = "26-12-30-02"
DALAMUD_HASH = "4e3667c16bfae362e389cb0fc24d2de6a8373b3bec083b8eb343b25dfaa6353e"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def match(pattern, value, label):
    require(isinstance(value, str) and re.fullmatch(pattern, value, re.ASCII), f"Invalid {label}")
    return value


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump(obj), encoding="utf-8", newline="\n")


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def git(directory, *args):
    return subprocess.check_output(["git", "-C", str(directory), *args], encoding="utf-8").strip()


def api(path, *, payload=None, method="GET"):
    """Use the runner's scoped gh identity. Only retry read-only requests."""
    cmd = ["gh", "api", "--method", method, path]
    if payload is not None:
        cmd += ["--input", "-"]
    for delay in (1, 3, 0):
        result = subprocess.run(cmd, input=dump(payload) if payload is not None else None,
                                capture_output=True, encoding="utf-8")
        if result.returncode == 0:
            return json.loads(result.stdout) if result.stdout.strip() else None
        if method != "GET" or not delay or re.search(r"HTTP 4\d\d", result.stderr):
            status = re.search(r"HTTP \d+", result.stderr)
            raise RuntimeError(f"GitHub {method} {path.split('?')[0]} failed: "
                               f"{status[0] if status else 'check gh connectivity and permissions'}")
        time.sleep(delay)


def source_commit(repo, ref):
    match(r"[a-zA-Z0-9_][a-zA-Z0-9_/.-]{0,149}", ref, "branch, tag or SHA")
    require(".." not in ref and "//" not in ref and not ref.endswith("/"), "Bad source ref")
    commit = api(f"repos/{repo}/commits/{quote(ref, safe='')}")
    return match(SHA, commit["sha"], "source SHA")


def jobs_for(text):
    names = [s.strip() for s in text.replace("，", ",").split(",")]
    require(len(names) <= 48, "Too many job names")
    for name in names:
        match(JOB, name, "job (example: SamuraiAI,MachinistAI)")
    require(len({s.lower() for s in names}) == len(names), "Duplicate job name")
    return sorted(names)


def host_version(base, run_number, attempt):
    match(VERSION, base, "host base version")
    require(type(run_number) is int and type(attempt) is int and run_number > 0 and 1 <= attempt <= 9,
            "Start a new workflow run after nine attempts")
    revision = run_number * 10 + attempt
    require(max(*map(int, base.split(".")), revision) <= 65534, "Assembly version overflow")
    return f"{base}.{revision}"


def release_url(tag, name):
    return f"{WEB}/releases/download/{tag}/{name}"


def file_info(path):
    return {"size": path.stat().st_size, "sha256": sha256(path)}


def check_control():
    require(os.environ.get("GITHUB_REPOSITORY") == REPO and
            os.environ.get("GITHUB_REF") == "refs/heads/main" and
            os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch",
            "Use the preview repository's main branch for manual runs")


def safe_notes(notes):
    notes = notes.strip()
    require(len(notes) <= 240 and not any(ord(c) < 32 for c in notes),
            "Use a single line of notes, at most 240 characters")
    require("::" not in notes and not any(c in notes for c in "<>@\x60[]") and not re.search(r"https?://", notes, re.I),
            "Notes must be plain text without links or mentions")
    return notes
