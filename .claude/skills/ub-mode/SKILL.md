---
name: ub-mode
description: >
  Mandatory for every code change in Mi Conjunto (backend or web/): load it
  before writing or changing code, and run its Self-review on your own diff
  before declaring the change done. Every change follows First Make it Work,
  then Then Make it Right, then Follow Practice. Also when the user runs
  /ub-mode or asks for the reduced principles.
---

# ub-mode

Every time you are asked to make a change follow:

- First Make it Work.
- Then Make it Right.
- Follow Practice
- Finish with the Self-review.

There is no reviewer after you: the author of the code guarantees its quality. Anything this skill or the `CLAUDE.md` files forbid that you find in your change is fixed in the same change, not reported for later.

# First Make it Work

## Laziness Protocol

- One decision lives in one place.
- Ship the smallest edit that solves the problem.

## Foundational Thinking

- Get the data shape right before you write the logic.
- Do first whatever helps every later phase.
- If a concurrent writer would matter, do not share state.

## TDD

- Write the failing test before you change the code.
- See it fail for the reason you expect.
- Make the smallest change that makes it pass.
- If an honest test is impractical, do not write a bad one.

## Redesign From First Principles

- Do not bolt a new requirement onto the old design.
- Ask what you would have built if it had been there from the start, think that through, and deliver it in pieces.

## Attack the Premise

- When two fixes that share one premise fail the same gate, write that premise in one sentence and count which actors hold the imbalance.
- Remove the assignment.
- Do not start another fix until you have done that.

## Subtract Before You Add

- Take complexity out before you add anything.

## Outcome-Oriented Execution

- Aim at the end state you can check.
- A break in the middle is allowed when you planned it and can undo it.

## Build the Lever

- If the work is not obvious at a glance, build the tool that does it.
- Do one unit by hand, then make the tool match that unit.

## Architecture

### Model the Domain

- Put the domain in a structure that makes the illegal states impossible.
- Maintain a glossary of domain terms.
- If the code is already clear and local, leave it.

### Boundary Discipline

- Check the data where it enters.
- Inside, trust it.
- Keep the business logic in a pure function.

### Type System Discipline

- Make the illegal value impossible to write.
- Parse outside data once, where it comes in.
- Do not silence the compiler.

### Make Operations Idempotent

- Running it twice, or running it after a crash halfway through, ends in the same state.

### Separate Before Serializing Shared State

- If they do not need the same mutable thing, give each its own.
- If they do, allow one writer, and enforce that in the structure.

# Then Make it Right

## Fix Root Causes

- Reproduce it.
- Fix the cause.
- A guard that only hides the crash is not a fix.

## Sequence work into verifiable units

- Finish one small unit and check it.
- Then start the next.

## Test Behavior, Not Implementation

- The test calls the code the way its user does and checks the result that user would see.
- If the test would still pass when every function returned nothing, throw it out.

Never add a dependency for these tools without asking the author.

## Crapper

- In this repository the crapper is ruff's `C901` (complexity at most 10, in `just lint` and the gate) together with the 90 % coverage per module: CRAP grows with complexity and with uncovered lines.
- Reduce each function under CRAP 10 by splitting it, by testing it, or both.
- Consider whether case statements are worth reducing.
- A `# noqa: C901` marks debt from before the rule; a function you touch that carries one is split in the same change when that is reasonable, never given a new one.

## Dryer

- In this repository the dryer is `just dup` (jscpd, functions 0.8 similar or more, backend and frontend). It fails on a clone that is not in `jscpd-baseline.json`, next to this skill.
- Eliminate duplication that ranks 0.8 or above.
- Never add a new clone to the baseline. After removing known clones, `just dup-baseline` shrinks it: it rewrites the baseline from the current scan, so it runs `just dup` first and stops on a new clone. Check that the baseline's diff only removes entries or lowers counts.

## Mutator

- In this repository the mutator is `just mutate <module>` (mutmut) for the backend and `just web-mutate "<files>"` (Stryker) for the frontend. Run them on the module or files you changed, never the whole project at once.
- Cover the uncovered.
- Kill the survivors.
- Delete dead code.

## Refactoring

- Pin what the code does.
- Change the structure.
- Prove the behavior did not change.

# Practice

## Keep a Log

- Keep a log of every action you take and the reason you took it.
- Report that log upon completion.

## Guard the Context Window

- Keep the main thread small.
- Send the bulk elsewhere, and keep the summary.

## Worktree Cleanup

- Find what is safe to remove, confirm nothing still in use needs it, then reclaim the disk.
- Uncommitted work waits for a decision.

## Commit and Push

- Commit often, in small ordered commits.
- Each commit says why, what changed, and how you proved it.
- Push the branch and open a pull request only when asked; never push to the default branch.

# Self-review

Before declaring a change done, read your own diff (`git status --short`, `git diff HEAD`, `git diff master...HEAD`, untracked files in full) as if someone else had written it. Read the `CLAUDE.md` of every module it touches and the active milestone in `ROADMAP.md` first. Fix every violation in the same change; take to the author only what needs a business decision. Skip what ruff, mypy, pyright and `tests/test_architecture.py` already enforce, unless the change weakened one of them.

1. **Business rules.** Every rule, limit, permission, cutoff or state transition traces to the module `CLAUDE.md`, an approved decision or the milestone's criteria. One that does not is an assumption: remove it or ask.
2. **Data integrity and concurrency.** An invariant two simultaneous requests could break is held by PostgreSQL (unique constraint with `ON CONFLICT`, `FOR UPDATE` on the parent row, exclusion constraint, `SKIP LOCKED`), not by a read-then-write in Python. Every `(C)` rule touched has a concurrent test against real PostgreSQL (`concurrency-test` skill). Under RLS, `FOR UPDATE` locks only visible rows.
3. **Transactions.** Repositories never commit; the route commits once before answering. A failure leaves nothing half-written. Work tied to a fact is saved in the same transaction as the fact.
4. **Time and numbers.** No system clock in `domain/`; UTC from `Clock`; `Decimal` or `int`, never `float`, never silently rounded.
5. **Migrations.** `downgrade()` undoes `upgrade()`; the schema works with the previous code; models and migrations agree; no merged migration was edited (`git log` on the file).
6. **Tests.** They assert behavior, status codes, error bodies and state, not lines executed. Integration tests run as the application role. No test that cannot fail, no mock that hides the database behavior under test, failure paths covered.
7. **Quality.** Each function you touched is small and does one thing; no duplicated logic; no dead code; names say what the code means in the domain; no `Any`, unjustified `cast()` or silenced checker. `just lint` (complexity) and `just dup` pass; for a change in business logic, `just mutate <module>` or `just web-mutate "<files>"` leaves no surviving mutant in the code you changed, or each survivor is an equivalent mutant you can explain.
8. **Documentation truth.** New tables, `api.py` exports and approved decisions are in the module `CLAUDE.md`; `README.md` and `ROADMAP.md` do not describe unmerged work as done.

Tenant isolation and security have their own independent review: after this one, run the `security-reviewer` subagent when the change touches a community-scoped table, a migration, auth, permissions, settings, uploads or logging (root `CLAUDE.md`, "Finishing a change").
