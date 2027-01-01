---
name: correct
description: "Find the mistakes agents keep repeating in this project and make each one impossible, after checking that the correction holds. Try structure first, then a type or check that fails, then a test, and write docs last. Use when the user corrects you or says agents keep making the same mistake. Also /correct."
---

# Correct

Fix the mistake. If it has happened before, change the project so that the next agent can't repeat it. Assume that the next agent sees only the files it opened and copies the nearest example. A change that looks right from one file should be right for the whole project.

## Check the correction first

A correction can be wrong, or right only for the case it came up in. Check it against the code, the data, and the record before you change anything.

- If the evidence agrees, go on.
- If the evidence disagrees, say so, show the evidence, and write no rule.
- If you can't tell, ask, and say what would settle it.

Limit each rule to what the evidence shows, not to the words of the remark. "Don't use a t-test here" about six skewed samples does not mean "never use t-tests".

## Prevent the mistake

Do this when the mistake has happened before, or when the user asks you to look for repeated mistakes. Look for earlier cases in the commits, reverts, review comments, `decisions.tsv`, and `CLAUDE.md`. Fix the most frequent mistakes first. For each one, use the first option that works:

1. **Change the structure.** Keep each parameter, sample sheet, and dataset loader in one place. Delete old scripts and notebooks that an agent would copy.
2. **Make the bad value fail.** Use a type it can't fit, or a check that stops the run with an error that names what to use instead.
3. **Add a test** on a small input with a known answer.
4. **Write a rule in `CLAUDE.md`** only when none of the above can enforce it. An agent can skip a written rule. If a mistake happened despite a written rule, use one of the options above. Delete the rule once a check enforces it.

Confirm that each new check fails on the past mistake. Make it run every time the pipeline runs, and in CI if the project has it.

**Reply:** what you changed and which option you used, and why the earlier ones didn't work. Name any correction you disagreed with, and give the evidence.
