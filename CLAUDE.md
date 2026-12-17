# Ammeter Testing Framework

A Python framework for testing three emulated ammeters (Greenlee, ENTES, CIRCUTOR). This is a take-home hiring exercise.

## Specification

Read the [specification](docs/specs/ammeter-test-specification.md) before designing or changing anything. It is imported here:

@docs/specs/ammeter-test-specification.md

- Refer to requirements by ID (for example `SAMP-1`) in designs, tests and commit messages.
- The files in `Exam/` are the original requirements. Do not edit them.
- If a requirement is unclear, ask, then record the decision in the specification.

## Process

Work through these stages in order, and get the user's approval before moving to the next:

1. Specification (approved)
2. Design (next; not started)
3. Implementation
4. Testing
5. Documentation and delivery

Do not change code until the specification and design are approved.

## Layout

- `main.py`: starts the emulators
- `Ammeters/`: emulators and the client that queries them
- `src/`: testing framework and utilities
- `config/config.yaml`: test configuration
- `docs/specs/`: specifications
- `.claude/skills/deliver-to-github/`: skill for delivering the work to GitHub

## Commands

Run from the repository root:

- `pip install -r requirements.txt`: install dependencies
- `python main.py`: start the emulators

## Delivery

The GitHub repository is public. Deliver work only through the `deliver-to-github` skill, which checks for secrets and personal data and asks for approval before pushing.

- Work on a side branch, such as `design/initial-design`, and offer it to `main` through a pull request.
- Never commit or push directly to `main`.
- Never merge a pull request: the user reviews and merges it on GitHub.
- Before anything is pushed, the user reviews every change line by line in Meld and approves it.
