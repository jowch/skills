---
name: create-verification-skill
description: "Generate a project-local skill that checks a research project's analyses: how to run each one, what its plots should show, and a known-answer check where one exists. Use when the user asks to set up verification for a project. Also /create-verification-skill."
---

# Create a verification skill

A research project needs a scripted way to show that its analyses give the right answer. This skill writes that as a project-local skill, `.claude/skills/verify-<project>/`, tailored to the repo. Write it for the next agent, who will read it cold, mid-task, with no memory of the project.

## 1. Read the project, not the user

Answer these from the repo. Ask the user only what you can't find.

- **Outputs.** What does the project produce that someone will read or build on? Figures, tables, processed datasets, model fits, numbers in a draft.
- **Run.** How does the pipeline run? Prefer the project's own entry point: a Makefile, a Snakemake or Nextflow workflow, a run script, the README. Note the environment file, where the raw data lives and how to get it, and how long a full run takes.
- **Analyses.** Which steps lead from raw data to each output? QC, normalization, a model fit, a statistical test, the code behind a figure.
- **Plots.** Which plots does each analysis make, and what should each one show if the analysis is right? Controls separate from samples, a known marker in the expected cluster, a fit that follows the data.
- **Known answers.** For which analyses is there an input with an answer you know without running the code? Simulated data with a planted effect, a case small enough to work out by hand, a published value for a public dataset. Not every analysis has one.
- **Isolation.** Where can a run write without touching raw data or committed results?

If the pipeline doesn't run as checked in, fix that first or report exactly what fails. A skill written against a broken pipeline teaches wrong steps.

## 2. Write the skill

Write `.claude/skills/verify-<project>/SKILL.md`. Its frontmatter has `name: verify-<project>` and a `description` that names the project and says when to use it: after changing an analysis, and before reporting a result that depends on one. Without frontmatter the skill never loads. Fill these sections from what you found, with no placeholders left:

- **Setup.** The commands that create the environment and get the data, and one read-only check that both are right: package versions match the lockfile, and the raw files exist with the expected size or checksum.
- **Run.** How to run one analysis and the whole pipeline with output going to a scratch directory. Never write into raw data or committed results.
- **Check.** One script that runs every known-answer check in a few minutes and exits non-zero on a failure, and one command that renders every plot. Show both commands in the skill body.
- **Evidence.** Run the code that produced the result, whether it is a script, a workflow, or a notebook. Don't rewrite it to check it. Compare the output with something the code didn't produce: a known answer, a count taken straight from the raw files, a published value. Look at every plot and compare it with what the analysis file says it should show. A failed check is a finding. Report it, and never loosen the check to make it pass.
- **Cleanup.** Delete scratch outputs. Keep the evidence in a directory the skill names.

Commit the known-answer inputs with the skill, and keep them small. Add one line to `CLAUDE.md` that names the skill and its check command.

## 3. Map the analyses

Create `analysis-map/README.md` in the skill directory, plus one file per analysis. Start with the 3 to 5 analyses the main results depend on. Follow the shape in [`references/analysis-map-example/`](references/analysis-map-example/). Each file has four H2s:

- `Inputs and outputs`: the files it reads and writes.
- `How to run it`: the exact command.
- `How to check it`: what each plot should show, and the known-answer input with its expected result and tolerance where one exists.
- `Gotchas`: traps that waste a run or give a wrong answer that looks right.

## 4. Prove the skill before handing it over

Run it end to end once: the setup check, one mapped analysis, its plots, the check script, and cleanup. Give one known-answer check an input where the answer should change, such as the same data with the known effect removed, and confirm it fails. A check that can't fail proves nothing. Confirm the evidence survived cleanup. A skill that was never run is a draft.

## 5. Point at maintenance

Tell the user to run `/maintain-verification-skill` after the pipeline changes.
