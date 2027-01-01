---
name: create-verification-skill
description: "Write or update a project's own verification skill: how to run its analyses or features, and what each should show if it is correct. Use when the user asks to set up verification for a project, or when a project that has a verification skill adds, removes, or renames an analysis or feature, or changes how one runs. Also /create-verification-skill."
---

# Create a verification skill

Write `.claude/skills/verify-<project>/SKILL.md`. It gives an agent with no memory of the project the facts it needs to prove that the project's work is correct. Its frontmatter description names the project, and says to use it after a change and before reporting that something works or that a result holds.

Read the repo first. Ask the user only for what the repo doesn't say. If the project doesn't run as checked in, report exactly what fails before you write the skill.

## What to write

Say how to set up the environment and get the data. Then start with the results and features that matter most. For each one, say:

- how to run it with the project's own command, without writing into raw data or committed results
- what to look at, such as a plot, a screen, or an output file
- what it should show if it is correct
- what to compare it with that the code didn't produce, such as a known answer. If there is nothing, say so.
- what can give a wrong answer that looks right

Put a check in a script when a script can do it. The rest of the layout depends on the project. See [an example for one analysis](references/pseudobulk-de.md).

## Try it before you hand it over

Follow the finished skill once, and open what it tells the agent to look at. Confirm that each automated check can fail. Give it an input where the answer should change, such as data with no planted effect.

## Update it when the project changes

When you update the skill, run everything in it, and add results or features that the project now depends on.

If the skill and the project disagree, find out which one is wrong. If the skill is out of date, fix the skill and run that part again. If the project is wrong, tell the user and leave the project's code alone. Never loosen a check to make it pass.
