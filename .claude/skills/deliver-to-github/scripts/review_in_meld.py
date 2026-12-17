#!/usr/bin/env python3
"""Open Meld with a line-by-line view of everything a delivery will send to GitHub.

Left side:  the files as they are on GitHub now, on the branch the work will land on
            (the side branch if it was pushed before, otherwise main).
Right side: the files as they will be after the push: unpushed commits plus the
            planned uncommitted changes.

Run from the repository root, with the paths you plan to commit:
  python3 -I .claude/skills/deliver-to-github/scripts/review_in_meld.py <path> [<path> ...]

Nothing in the repository is changed or staged: both sides are copied into a new
temporary folder. Meld opens in its own window and this script returns at once.
Exit code: 0 = Meld opened, 1 = nothing to review, 3 = Meld could not be opened.
"""

import os
import shutil
import subprocess
import sys
import tempfile


def git(*args, binary=False):
    result = subprocess.run(["git", *args], capture_output=True)
    if binary:
        return result.stdout if result.returncode == 0 else None
    return result.stdout.decode("utf-8", "replace").strip()


def github_base():
    """The GitHub branch the work will be compared against, e.g. origin/main."""
    branch = git("branch", "--show-current")
    for ref in (f"origin/{branch}", "origin/main"):
        if git("rev-parse", "--verify", "-q", ref):
            return ref
    return None  # empty repository: everything is new


def write(root, path, data):
    target = os.path.join(root, path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "wb") as f:
        f.write(data)


def main():
    planned = sys.argv[1:]
    base = github_base()
    has_head = bool(git("rev-parse", "--verify", "-q", "HEAD"))

    # Files changed by unpushed commits, plus the planned uncommitted ones.
    committed = []
    if has_head:
        committed = git("diff", "--name-only", base, "HEAD") if base else git("ls-tree", "-r", "--name-only", "HEAD")
        committed = committed.splitlines()
    paths = sorted(set(committed) | set(planned))
    if not paths:
        print("Nothing to review: no unpushed commits and no planned files.")
        return 1

    review = tempfile.mkdtemp(prefix="delivery-review-")
    before, after = os.path.join(review, "on-github"), os.path.join(review, "to-be-pushed")
    os.makedirs(before)
    os.makedirs(after)

    for path in paths:
        old = git("show", f"{base}:{path}", binary=True) if base else None
        if old is not None:
            write(before, path, old)
        if path in planned:
            # Planned files are taken from the working folder; a missing one is a deletion.
            if os.path.isfile(path):
                with open(path, "rb") as f:
                    write(after, path, f.read())
        else:
            new = git("show", f"HEAD:{path}", binary=True) if has_head else None
            if new is not None:
                write(after, path, new)

    print(f"Comparing {len(paths)} file(s) against {base or 'an empty repository'}:")
    for path in paths:
        print(f"  {path}")

    meld = shutil.which("meld")
    if not meld or not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY") or os.name == "nt"):
        print("Meld could not be opened (not installed, or no screen available).")
        return 3
    # Start Meld in its own session so it stays open after this script ends.
    subprocess.Popen(
        [meld, "-L", f"On GitHub ({base or 'empty'})", "-L", "To be pushed", before, after],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
    )
    print(f"Meld opened. Review copies are in {review}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
