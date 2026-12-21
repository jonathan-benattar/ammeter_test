# Ammeter Testing Framework

A Python framework for testing three emulated ammeters (Greenlee, ENTES, CIRCUTOR). This is a take-home hiring exercise.

## Specification and design

- Build each milestone from the [design](docs/design/ammeter-test-design.md) and the [test plan](docs/design/test-plan.md). They already turn the requirements into decisions and tests.
- Go back to the [specification](docs/specs/ammeter-test-specification.md) when a new question comes up, or when the design looks wrong or incomplete, to see what the requirement really asks.
- Refer to requirements by ID (for example `SAMP-1`) in designs, tests and commit messages.
- The files in `Exam/` are the original requirements. Do not edit them.
- If a requirement is unclear, ask, then record the decision in section 9 of the specification. If the decision changes the design, update the design and the test plan as well.

## Process

Work through these stages in order, and get the user's approval before moving to the next:

1. Specification (approved)
2. Design (approved: [design](docs/design/ammeter-test-design.md) and [test plan](docs/design/test-plan.md))
3. Implementation, in milestones M1 to M6 (see section 7 of the [test plan](docs/design/test-plan.md))
4. Testing: run the whole test suite and check that CI passes on Linux, macOS and Windows
5. Documentation and delivery (milestone M7)

Do not change code until the specification and design are approved.

Each milestone is one cycle: write its code and the tests the test plan lists for it, run every test written so far, review the changes in Meld, and deliver them in their own pull request on their own branch (for example `impl/m1-supplied-code-fixes`). Get the user's approval before starting the next milestone.

At the end of each milestone, update its Status in the milestone table (section 7 of the [test plan](docs/design/test-plan.md)), in the same pull request.

## Layout

- `main.py`: starts the emulators and prints one reading from each
- `Ammeters/`: emulators and the client that queries them
- `src/`: testing framework and utilities
- `config/config.yaml`: test configuration
- `docs/specs/`: specifications
- `docs/design/`: design and test plan
- `.claude/skills/deliver-to-github/`: skill for delivering the work to GitHub

## Commands

Run from the repository root:

- `pip install -r requirements.txt`: install dependencies
- `python main.py`: start the three supplied emulators, print one reading from each, and exit
- `python -m src run`: test every configured ammeter (`python -m src --help` lists the other commands)
- `pytest`: run the tests

## Delivery

The GitHub repository is public. Deliver work only through the `deliver-to-github` skill, which checks for secrets and personal data and asks for approval before pushing.

- Work on a side branch, such as `design/initial-design`, and offer it to `main` through a pull request.
- Never commit or push directly to `main`.
- Never merge a pull request: the user reviews and merges it on GitHub.
- Before anything is pushed, the user reviews every change line by line in Meld and approves it.
