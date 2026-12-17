#!/usr/bin/env python3
"""Scan what is about to be pushed for secrets and other things that shouldn't go public.

Looks at the lines being ADDED by:
  - the files you plan to commit (or, with no paths given, what is already staged)
  - local commits that are not on any remote yet (they get published by the push too)
It also warns about personal home-folder paths, binary files (their contents cannot be scanned)
and personal author emails, which are published in every commit's metadata.

Run from inside the repo:
  python3 -I <skill-dir>/scripts/scan_secrets.py <path> [<path> ...]   # files you plan to commit
  python3 -I <skill-dir>/scripts/scan_secrets.py                        # what is already staged
Paths are checked in a temporary copy of git's index, so nothing in the repo is staged or changed.
Exit code: 0 = clean, 1 = warnings only (ask the user), 2 = blockers (do not commit/push).
"""

import ipaddress
import os
import re
import shutil
import subprocess
import sys
import tempfile

BLOCK, WARN = "BLOCK", "WARN"

# Files that should practically never be committed.
SECRET_FILE_PATTERNS = [
    (re.compile(r"(^|/)[^/]*\.(pem|key|p12|pfx|ppk|kdbx|keystore|jks)$", re.I), "private key or keystore file"),
    (re.compile(r"(^|/)id_(rsa|dsa|ecdsa|ed25519)(\.pub)?$"), "SSH key file"),
    (re.compile(r"(^|/)\.env(\.[^/]*)?$"), ".env file (usually holds secrets)"),
    (re.compile(r"(^|/)\.aws/(credentials|config)$"), "AWS credentials file"),
    (re.compile(r"(^|/)credentials(\.json)?$", re.I), "credentials file"),
    (re.compile(r"(^|/)\.netrc$|(^|/)\.git-credentials$"), "stored login credentials"),
]
# .env.example / .env.sample are templates, not secrets.
SAFE_FILE = re.compile(r"\.env\.(example|sample|template)$")

CONTENT_PATTERNS = [
    (BLOCK, re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "private key"),
    (BLOCK, re.compile(r"\b(AKIA|ASIA)[A-Z0-9]{16}\b"), "AWS access key ID"),
    (BLOCK, re.compile(r"aws_secret_access_key\s*[=:]\s*\S{20,}", re.I), "AWS secret access key"),
    (BLOCK, re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{30,}\b"), "GitHub token"),
    (BLOCK, re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"), "Slack token"),
    (BLOCK, re.compile(r"\bsk-(ant-)?[A-Za-z0-9_-]{20,}\b"), "API secret key"),
    (WARN, re.compile(r"(password|passwd|secret|api[_-]?key|access[_-]?token)\s*[=:]\s*['\"][^'\"\s]{8,}['\"]", re.I),
     "hard-coded password/secret"),
]
IPV4 = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])")
# Not preceded by $ { / or a word char, so "$GITHUB_TOKEN@github.com" and "https://user@host" in URLs aren't flagged.
EMAIL = re.compile(r"(?<![\w$/{.%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
# A home folder path reveals a username, e.g. /home/<name>, /Users/<name> or C:\Users\<name>.
HOME_PATH = re.compile(r"(?:/home/|/Users/|\b[A-Za-z]:[\\/]+Users[\\/]+)([A-Za-z0-9._-]+)")
# Commit author emails that are safe to publish.
SAFE_EMAIL_ENDINGS = ("@anthropic.com", "@example.com", "@users.noreply.github.com")
BIG_FILE_BYTES = 5 * 1024 * 1024


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, errors="replace").stdout


def use_temp_index(paths):
    """Stage `paths` into a throwaway copy of the index, so the real one is untouched."""
    real_index = os.path.abspath(git("rev-parse", "--git-path", "index").strip())
    tmp_dir = tempfile.mkdtemp(prefix="scan-index-")
    tmp_index = os.path.join(tmp_dir, "index")
    if os.path.exists(real_index):
        shutil.copyfile(real_index, tmp_index)
    os.environ["GIT_INDEX_FILE"] = tmp_index  # inherited by every git call below
    result = subprocess.run(["git", "add", "-A", "--", *paths], capture_output=True, text=True)
    if result.returncode != 0:
        print(f"ERROR: could not check these paths: {result.stderr.strip()}")
        sys.exit(3)
    return tmp_dir


def unpushed_commits():
    if not git("rev-parse", "--verify", "-q", "HEAD").strip():
        return []  # no commits yet
    return git("rev-list", "HEAD", "--not", "--remotes").split()


def added_lines(diff_text):
    """Yield (path, line_number, text) for every added line in a unified diff."""
    path, line_no = None, 0
    for raw in diff_text.splitlines():
        if raw.startswith("+++ "):
            target = raw[4:]
            path = None if target == "/dev/null" else target[2:] if target.startswith("b/") else target
        elif raw.startswith("@@"):
            m = re.search(r"\+(\d+)", raw)
            line_no = int(m.group(1)) if m else 0
        elif raw.startswith("+") and path:
            yield path, line_no, raw[1:]
            line_no += 1
        elif not raw.startswith("-"):
            line_no += 1 if raw.startswith(" ") else 0


def mask(text):
    text = text.strip()
    return text[:4] + "…" + f"({len(text)} chars)" if len(text) > 8 else "…"


def is_public_ip(s):
    try:
        ip = ipaddress.IPv4Address(s)
    except ValueError:
        return False
    return ip.is_global  # excludes private, loopback, 0.0.0.0, link-local, documentation ranges


def main():
    paths = sys.argv[1:]
    tmp_dir = use_temp_index(paths) if paths else None
    try:
        return scan(planned="planned commit" if paths else "staged changes")
    finally:
        if tmp_dir:
            shutil.rmtree(tmp_dir, ignore_errors=True)


def scan(planned):
    findings = set()
    commits = unpushed_commits()
    sources = [(planned, git("diff", "--cached", "-U0", "--no-color", "--no-ext-diff"))]
    for c in commits:
        sources.append((f"commit {c[:7]}", git("show", "-U0", "--no-color", "--no-ext-diff", "--format=", c)))

    files = set(git("diff", "--cached", "--name-only", "--diff-filter=AM").split("\n"))
    for c in commits:
        files |= set(git("show", "--name-only", "--diff-filter=AM", "--format=", c).split("\n"))
    for f in filter(None, files):
        if SAFE_FILE.search(f):
            continue
        for pattern, why in SECRET_FILE_PATTERNS:
            if pattern.search(f):
                findings.add((BLOCK, f, 0, why, ""))
        size = git("cat-file", "-s", f":{f}").strip()
        if size.isdigit() and int(size) > BIG_FILE_BYTES:
            findings.add((WARN, f, 0, f"large file ({int(size) // 1024 // 1024} MB)", ""))

    for where, diff in sources:
        for path, line, text in added_lines(diff):
            for level, pattern, why in CONTENT_PATTERNS:
                m = pattern.search(text)
                if m:
                    findings.add((level, path, line, f"{why} [{where}]", mask(m.group(0))))
            for m in IPV4.finditer(text):
                if is_public_ip(m.group(1)):
                    findings.add((WARN, path, line, f"public IP address {m.group(1)} [{where}]", ""))
            for m in HOME_PATH.finditer(text):
                findings.add((WARN, path, line, f"home folder path revealing the username '{m.group(1)}' [{where}]", ""))
            for m in EMAIL.finditer(text):
                if not m.group(0).endswith(SAFE_EMAIL_ENDINGS):
                    findings.add((WARN, path, line, f"email address {m.group(0)} [{where}]", ""))

    # Binary files show no added lines in a diff, so their contents were not checked above.
    numstats = [git("diff", "--cached", "--numstat", "--no-renames")]
    numstats += [git("show", "--numstat", "--no-renames", "--format=", c) for c in commits]
    for line in "\n".join(numstats).splitlines():
        parts = line.split("\t")
        if len(parts) == 3 and parts[0] == "-":
            findings.add((WARN, parts[2], 0, "binary file; its contents could not be scanned", ""))

    # The author email is published with every commit, separately from the files.
    emails = {git("config", "user.email").strip()}
    emails |= {git("show", "-s", "--format=%ae", c).strip() for c in commits}
    for email in sorted(filter(None, emails)):
        if not email.endswith(SAFE_EMAIL_ENDINGS):
            findings.add((WARN, "(commit author)", 0, f"commit author email {email} will be public", ""))

    print(f"Scanned: {planned} + {len(commits)} unpushed commit(s)")
    if not findings:
        print("CLEAN: nothing suspicious found")
        return 0
    for level, path, line, why, snippet in sorted(findings, key=lambda f: (f[0] != BLOCK, f[1], f[2])):
        loc = f"{path}:{line}" if line else path
        print(f"{level} {loc}: {why}" + (f" -> {snippet}" if snippet else ""))
    return 2 if any(f[0] == BLOCK for f in findings) else 1


if __name__ == "__main__":
    sys.exit(main())
