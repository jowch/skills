---
name: maintain-verification-skill
description: "Keep a research project's verification skill accurate after its analyses change: rerun every check, look at every plot, fix what the skill gets wrong, and add analyses the map lacks. Use when the user asks, or after an analysis is added, removed, or renamed, or the way one runs changes. Also /maintain-verification-skill."
---

# Maintain a verification skill

An analysis map goes out of date the moment the pipeline changes. This skill keeps a skill made by **create-verification-skill** accurate. The unit is the analysis: run every one and look at every plot, and leave sentence-by-sentence checking alone.

## Find the skill

Find the project's verification skill, usually `.claude/skills/verify-*/`. If there are several, ask which one. If there is none, stop and point at **create-verification-skill**.

## Edit scope

Edit only the verification skill's own directory: its SKILL.md, `analysis-map/`, check scripts, and known-answer inputs. Never change analysis code in this pass. When the map and the analysis disagree, decide which is wrong. If the map is out of date, fix the map. If the analysis is wrong, report it to the user.

## Pass

1. **Index.** Read `analysis-map/README.md` and list its sibling files. Fix missing, extra, and dead entries.
2. **Missing analyses.** Read recent commits for analyses that main results now depend on and the map lacks. Name the script before you call one missing. Add a file for each.
3. **Run.** Run the setup check, the check script, and every analysis file's commands, with output going to scratch.
4. **Look.** Open every plot and compare it with what its analysis file says it should show.
5. **Triage.** A wrong command, path, expected plot, or tolerance in the skill is out of date: fix it and rerun that analysis. An analysis that gives a wrong answer is a finding: record it for the user and keep it out of the skill's changes. Never loosen a check to make it pass.
6. **Report.** Say which analyses ran, which plots you looked at, what you fixed, and what you found wrong in the analyses. If nothing changed, say so and change nothing.
