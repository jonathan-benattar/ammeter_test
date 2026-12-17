---
name: deliver-to-github
description: Deliver this project's work to its public GitHub repository through a side branch and a pull request. Checks for secrets, personal data and files that must not be published, checks the project rules in CLAUDE.md, writes a commit message that names the requirement IDs involved, opens a line-by-line review of every change in Meld, shows a summary and waits for the user's OK, then commits, pushes the branch and opens a pull request for the user to review and merge. Use when the user wants to deliver, submit, push, publish or upload the project, open a pull request, or "put it on GitHub". Not for committing locally without pushing.
---

# Deliver to GitHub

This project is a hiring exercise, and its repository is **public**: everything pushed, including commit history and author details, can be read by anyone and cannot be fully taken back. So all checks happen *before* the commit, and the user sees a summary and approves it before anything leaves the machine.

Work is delivered on a **side branch** and offered to `main` through a **pull request**:

- Never commit or push directly to `main`.
- Never merge a pull request. The user reviews it on GitHub and merges it themselves.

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

Then work out the branch:

- **On `main`:** plan a new branch named `<kind>/<short-description>`, for example `design/initial-design` or `fix/circutor-command`. Kinds: `spec`, `design`, `feature`, `fix`, `test`, `docs`, `chore`. It is created in step 8, after the user's OK, and the uncommitted changes move onto it.
- **On a side branch:** keep using it if it is for the same piece of work. Check whether it already has an open pull request: `gh pr list --head <branch> --state open`. New commits pushed to that branch are added to the same pull request.

Before planning a new branch, make sure the local `main` matches GitHub (step 3), so the pull request shows only the new work.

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
git log --oneline main..origin/main    # merges on GitHub not yet in the local main
```

- **`main` is behind GitHub**, usually because the user merged a pull request: on `main` with uncommitted work, propose `git pull --ff-only` before creating the branch. It only moves `main` forward and changes no work in progress.
- **The side branch is behind its copy on GitHub:** the push will be rejected. Explain it, and propose `git pull --rebase`. Ask before running it.
- **`main` has local commits that are not on GitHub:** they would never reach a pull request. Stop and explain. The usual fix is to move them onto a side branch: create the branch, then reset `main` to `origin/main`. This rewrites local history, so get a clear yes for it specifically.

If anything causes conflicts, stop and walk the user through them.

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

## 7. Open the line-by-line review, show the summary and wait

First open Meld, a visual comparison tool, so the user can read every changed line before approving:

```bash
python3 -I .claude/skills/deliver-to-github/scripts/review_in_meld.py <path> [<path> ...]
```

Pass the same planned paths as in step 5. The script copies both sides into a temporary folder, so nothing in the repository changes:

- **Left:** the files as they are on GitHub now, on the branch the work will land on
- **Right:** the files as they will be after the push

It covers the planned uncommitted changes and any unpushed commits. Tell the user that Meld has opened in its own window, and list the files it shows. In Meld:
- Changed files are highlighted in the folder view. Double-click one to see it line by line.
- A file only on the right is new; a file only on the left will be deleted.

If the script exits with 3 (Meld is missing or there is no screen), say so and show `git diff` in the reply instead.

The approval covers exactly what Meld showed. If any planned file changes after the review, rerun the script and ask again.

Then show the summary:

```
Branch:  design/initial-design (new) → pull request into main
         (github.com/<owner>/<repo>, public)
Files:   A docs/specs/ammeter-test-specification.md
         M main.py
         … and what was left out, and why
Ignore:  .gitignore additions, if any
Checks:  project rules OK / issues listed; Python files parse
Scan:    clean / N warnings, listed
Author:  <name> <email>
Message: <first line>
PR:      new: "<title>"  /  adds to the open pull request #<n>
After this, everything above will be public on GitHub. main will not
change until you merge the pull request.
```

Ask the user to review the changes in Meld, then confirm, and **wait**. Only an explicit yes counts. If they want changes, adjust, reopen Meld and show the summary again. Approval given before the review, such as "deliver this and don't wait", does not count: the user always approves after seeing the changes in Meld.

## 8. Commit, push and open the pull request

In this order:

1. If on `main` and it was behind GitHub, `git pull --ff-only`.
2. If a new branch is planned, `git switch -c <branch>`. Uncommitted changes move with it.
3. Make the `.gitignore` changes, if any.
4. Stage the planned files by name: `git add <paths>`, never `git add -A` or `git add .`.
5. Commit.
6. If the branch's copy on GitHub had commits you didn't, `git pull --rebase` now, then rerun the scanner with no paths.
7. Push: `git push -u origin <branch>` the first time, then `git push`. Explain the first time that `-u` links the local branch to the one on GitHub.
8. If the branch has no open pull request, create one:

   ```bash
   gh pr create --base main --head <branch> --title "<title>" --body-file <file>
   ```

   Write the body to a temporary file outside the repository. It should cover:
   - what changed and why, with the requirement IDs involved
   - the checks that ran and the scan result
   - anything the reviewer should look at closely
   - any attribution lines the environment requires for pull requests

   If the branch already has an open pull request, the push has added to it. Don't open a second one.

If a step fails, explain the error plainly:
- **rejected, fetch first:** GitHub has newer commits on this branch. Go back to step 3.
- **authentication failed or 403:** the GitHub login is missing or expired. Suggest `gh auth status`, then `gh auth login`.
- **protected branch:** pushing to that branch isn't allowed. Check that you're on the side branch, not `main`.
- **"receiving end does not support this repository's hash algorithm":** the local repository and the GitHub repository use different hash formats (SHA-1 and SHA-256). Explain this and let the user choose a fix: for an empty GitHub repository, recreating it as SHA-1 is simplest.

## 9. Report

Finish with a short report:
- the branch, and the commit (short hash and message)
- the pull request link, from `gh pr view --json url`
- that `main` changes only when the user merges, which they do on the pull request page with **Merge pull request**
- anything deliberately left uncommitted, and anything the user should do next

## 10. After the user merges

When the user says the pull request is merged, check it with `gh pr view <n> --json state,mergedAt`, then tidy up:

```bash
git switch main
git pull --ff-only          # brings the merged work into the local main
git branch -d <branch>      # -d refuses to delete unmerged work
```

If GitHub did not delete the branch on merge, offer `git push origin --delete <branch>`, and ask first.
