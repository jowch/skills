---
name: correct
description: "Find the mistakes agents keep repeating in this project and make each one impossible, after checking that the correction holds. Try structure first, then a type or check that fails, then a test, and write docs last. Use when the user corrects you or says agents keep making the same mistake. Also /correct."
---

# Correct

The user keeps correcting agents in this project for the same mistakes. Change the project so the next agent can't make them.

Assume every contributor is an agent that sees only the files it opened, copies the nearest example, and takes the shortest path that runs. Design the project so a change that looks right from one file is right for the whole project.

On a single correction, check it as the next section says, then skip to the rule table at the end. Run the full sweep on /correct or when the user asks for it.

## Check the correction first

A correction can be wrong, or right only for the case it came up in. Before you fix anything or write a rule, check the correction against the code, the data, and the record. If the evidence agrees, go on. If it disagrees, say so, show the evidence, and write no rule. If you can't tell, ask, and say what would settle it.

Scope each rule to what the evidence shows, not to the words of the remark. "Don't use a t-test here" about six skewed samples is not "never use t-tests".

## Find the mistake classes

First, read recent commits, reverts, review comments, superseded rows in the decision log (`decisions.tsv`, see **keep-a-decision-log**), `CLAUDE.md`, and comments that explain workarounds. Group the mistakes into classes. A class counts once it has happened twice.

## Fix each class at the highest level that works

1. **Eliminate it with structure.** Give each piece of state one owner and each task one supported way: one sample sheet, one loader per dataset, one place for each parameter. Replace hand-synced lists with one source of truth. Delete old scripts, notebooks, and dead code an agent would copy.
2. **Make the bad state fail.** Use a type the bad value can't fit, or a check where the pipeline runs, so a run with the bad state stops. Make the error name the file, function, or parameter to use instead.
3. **Test the behavior.** Run the step on a small input where the answer is known. Fix or delete any test that still passes when the behavior it checks breaks, or that fails when only the internals change.
4. **Write docs or agent rules last, only for judgment calls.** Nothing fails when an agent skips them.

## Fix and prove

Then fix the most frequent classes now, one commit each. Prove each new check fails on a real past mistake. Make each check run every time the pipeline runs, and in CI if the project has it. An exception goes next to the check it skips, with a reason and the name of the person who approved it.

## Keep the rule table

Last, keep a table in `CLAUDE.md` that pairs each rule with what enforces it. When the user corrects you and the correction holds, fix the mistake. If the commits, the decision log or `CLAUDE.md` show the same mistake before, add the rule. If the rule was already there and nothing enforces it, that's a repeat, so fix it at the highest level in the same change. Drop a rule once its mistake can't happen.

**Reply:** each class with its evidence, the level you picked, and why a higher level didn't work. Name any correction you pushed back on, with the evidence.
