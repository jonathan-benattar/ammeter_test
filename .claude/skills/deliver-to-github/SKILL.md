---
name: deliver-to-github
description: Deliver this project's work to its public GitHub repository. Checks for secrets, personal data and files that must not be published, checks the project rules in CLAUDE.md, writes a commit message that names the requirement IDs involved, shows a summary and waits for the user's OK, then commits and pushes. Use when the user wants to deliver, submit, push, publish or upload the project, or "put it on GitHub". Not for committing locally without pushing.
---

# Deliver to GitHub

This project is a hiring exercise, and its repository is **public**: everything pushed, including commit history and author details, can be read by anyone and cannot be fully taken back. So all checks happen *before* the commit, and the user sees a summary and approves it before anything leaves the machine.

Explain each step in plain words. Gloss git terms such as "staged", "upstream" or "rebase" the first time they come up.

## 1. Look before touching anything

From the repository root, run and read:

```bash
git status
git branch --show-current
git remote -v
git log --oneline -5
gh repo view --json isPrivate,url    # confirms whether the repository is public
```

Stop and explain, without trying to fix it yourself, if:
- there is no remote, or the repository does not exist on GitHub. Creating one is outward-facing: ask first, including whether it should be public.
- a merge, rebase or cherry-pick is in progress, or there is no current branch (detached HEAD).
- there is nothing to commit and nothing to push. Say that everything is already on GitHub.

## 2. Check the project rules

Read `CLAUDE.md` and the specification it links to. Then check:

- **`Exam/` is unchanged.** These are the original exam files. If `git diff HEAD -- Exam/` shows changes, stop and ask.
- **The stage allows this change.** `CLAUDE.md` says which stage the project is in, and code must not change before the design is approved. If code changed while the project is still in specification or design, point it out.
- **Documentation is in step.** If code changed in a way the specification, README or examiner summary describe, say whether those were updated too.
- **The Python files parse.** Check every `.py` file you plan to commit without running it or writing cache files:

  ```bash
  python3 -I -c "import ast,sys; [ast.parse(open(f, encoding='utf-8').read(), f) for f in sys.argv[1:]]" <files.py>
  ```

  A failure doesn't block delivery, but list it in the summary.

## 3. Check what is on GitHub

```bash
git fetch
git status -sb
```

If GitHub has commits that aren't local, the push will be rejected. Explain it, and propose `git pull --rebase`. Ask before running it. If it causes conflicts, stop and walk the user through them.

**Never force-push** (`--force`, `--force-with-lease`, `+branch`) and never skip hooks (`--no-verify`). If the user explicitly asks for a force push, explain the risk and get a clear yes for that one push.

## 4. Plan the commit

Until the user approves the summary in step 7, only look and plan: do not stage files, edit `.gitignore`, pull or change anything else.

Go through every changed and untracked file (`git status --porcelain --untracked-files=all`). Commit the real work, and leave out what must not be published. For this project that means:

| Leave out | Why |
|---|---|
| `__pycache__/`, `*.pyc` | Generated. They can also contain the folder paths, and so the usernames, of whoever ran the code. |
| `.idea/`, `.vscode/` | Personal editor settings, often with folder paths |
| `.venv/`, `venv/` | Installed libraries |
| `.env`, keys, credentials | Secrets |
| Personal Claude Code settings | Local to one machine |
| `results/logs/` | Log files from test runs |

Sample results that the specification asks to deliver (DEL-3) do belong in the repository. Ask if you are unsure whether a results file is a deliverable.

If files to leave out are untracked, plan to add them to `.gitignore` and include that change in the commit. If you are unsure whether a file belongs, ask.

The result of this step is the list of paths to commit.

## 5. Scan for secrets and personal data

Run the scanner from the repository root with the planned paths:

```bash
python3 -I .claude/skills/deliver-to-github/scripts/scan_secrets.py <path> [<path> ...]
```

It checks the paths in a temporary copy of git's index, so nothing is staged. It also checks every local commit that is not on GitHub yet, because the push publishes those too. It reports:

- **BLOCK:** key files, private keys, and cloud, GitHub and API tokens.
- **WARN:** hard-coded passwords, public IP addresses, email addresses, home folder paths that reveal a username, binary files it could not read, large files, and a commit author email that is not a GitHub "noreply" address.

How to act on the exit code:

- **2 (BLOCK):** commit and push nothing until it's resolved. Explain what was found, where, and why it's dangerous.
  - *In a planned file:* drop that file from the plan and suggest a fix, such as an environment variable or an ignored file. The rest can be delivered once a rescan of the remaining paths is clean.
  - *In an earlier local commit* (the finding says `[commit abc1234]`): pushing would publish it even if today's files no longer contain it, so nothing can be pushed until that commit is fixed. The usual fix, once the current files are clean, is `git reset --soft origin/<branch>` and a fresh commit. This rewrites local history, so explain it and get a clear yes for it specifically.
  - *Already on GitHub:* tell the user to revoke the secret now, because deleting it later does not unpublish it.
- **1 (WARN):** list each warning in the summary and let the user decide on each one. A general "go ahead" is not a decision about a warning they haven't seen.
  - *Author email:* the user can keep it, or use their GitHub "noreply" address for this repository: `git config user.email <id>+<username>@users.noreply.github.com`. The address is shown at https://github.com/settings/emails. Changing it affects only new commits.
  - *Binary files:* say what each one is. The PDF in `Exam/` is expected. Any other binary file needs a reason.
- **0:** say the scan was clean.

The scanner is a safety net, not a guarantee. Also read the diff yourself for anything private that it would miss.

## 6. Write the commit message

- First line: what changed, in the imperative, under about 70 characters, for example `Add sampling configuration (SAMP-1 to SAMP-3)`.
- Name the requirement IDs involved, as `CLAUDE.md` asks.
- If needed, add a blank line and a short body explaining why.
- If the changes cover unrelated work, suggest splitting them into separate commits and let the user choose.
- Add any attribution lines the environment or project instructions require.

## 7. Show the summary and wait

```
Branch:  main → origin/main  (github.com/<owner>/<repo>, public)
Files:   A docs/specs/ammeter-test-specification.md
         M main.py
         … and what was left out, and why
Ignore:  .gitignore additions, if any
Checks:  project rules OK / issues listed; Python files parse
Scan:    clean / N warnings, listed
Author:  <name> <email>
Message: <first line>
After this, everything above will be public on GitHub.
```

Ask the user to confirm, and **wait**. Only an explicit yes counts. If they want changes, adjust and show the summary again. If they said beforehand to go ahead without waiting, treat that as the yes, but only when the scan is clean: warnings and blockers still need their decision.

## 8. Commit and push

In this order:

1. Make the `.gitignore` changes, if any.
2. Stage the planned files by name: `git add <paths>`, never `git add -A` or `git add .`.
3. Commit.
4. If GitHub had commits you didn't, `git pull --rebase` now, then rerun the scanner with no paths.
5. Push: `git push`, or `git push -u origin <branch>` if the branch has no upstream yet. Explain the first time that `-u` links the local branch to the one on GitHub.

If the push fails, explain the error plainly:
- **rejected, fetch first:** GitHub has newer commits. Go back to step 3.
- **authentication failed or 403:** the GitHub login is missing or expired. Suggest `gh auth status`, then `gh auth login`.
- **protected branch:** direct pushes aren't allowed. Offer to push a new branch and open a pull request.

## 9. Report

Finish with a short report:
- the commit (short hash and message) and the branch
- a link: `https://github.com/<owner>/<repo>/commit/<hash>`, built from the remote URL
- anything deliberately left uncommitted, and anything the user should do next
