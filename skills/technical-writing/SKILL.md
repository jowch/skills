---
name: technical-writing
description: "Layered writing standard for research and technical text: Diátaxis structure, Google developer style sentences, STE instruction rules, Global English syntax, plus rules for reporting numbers, claims and figures. Use for /technical-writing or when writing or reviewing a report, methods, results, figure legends, protocols, docs, READMEs, PR descriptions, or commit messages."
---

# Technical writing

Write so a tired scientist understands on the first read.

- Cut every word that does no work.
- Use the short, everyday word: "use", not "utilize".
- When a rule makes a sentence worse, fix the sentence another way or leave it alone.
- Write the real symbol, file, flag, gene, reagent, or command name, not a synonym or a description of it.
- Don't invent jargon. Use the words a colleague in the field would say out loud. Say what a named method means the first time.

## Vary the rhythm

- Mix sentence lengths. Split the sentence that carries two thoughts. Keep the long sentence that carries one.
- Have a view in explanation. Keep reference dry.
- Be specific. Not "batch effects can cause issues" but "batch 2 shifts every donor's mean by 0.8 log units".

## Pick the mode first (Diátaxis)

One document, one mode. Don't mix modes. Split and link instead.

- **Tutorial: learning by doing.** Say what the learner will build. Every step produces a visible result, and you say what they should see. Explanation gets one clause and a link.
- **How-to: steps to a goal.** Solve the reader's problem. Assume competence. Action only. Allow forks. Name the guide by the task. A protocol is a how-to.
- **Reference: facts for lookup.** Only describe. Be dry, complete, and sure. Mirror the structure of the thing described. A methods section is reference: enough to repeat the work, no justification beyond one clause.
- **Explanation: understanding and why.** One bounded topic. Give context: design decisions, history, constraints, alternatives. Opinion is allowed here and nowhere else. A discussion section is explanation.

A results section reports what was measured and the claim it supports. Interpretation beyond that claim goes in the discussion.

## Report numbers so they can be checked

- Every number in the text comes from a committed script or table. Name it, and make the number true at the commit that lands it.
- Give the effect, its uncertainty, and n together: "2.1-fold higher (95% CI 1.6 to 2.8, n = 6 donors)".
- Say what n counts: cells, wells, animals, donors. Cells from one donor are not independent replicates.
- Name the test whenever you write a p-value. Give the correction when there are many tests.
- Match the claim verb to the evidence. "Causes" and "is required for" need an intervention with controls. An observational result "is associated with". A result seen once is reported as unreplicated. The `claim-ledger` skill enforces this for claims it holds.
- A figure legend lets the figure stand alone: what each mark and colour is, what the error bars are, n, and the test.

## Write sentences to the reader (Google developer style)

- Talk to the reader as "you", in the present tense. In methods, past tense for what was done is fine.
- Say who does what. Passive is fine only when the actor is unknown or beside the point.
- Write instructions as commands. Put the condition before the instruction and the common case first.
- No buzzwords, no figurative language, no "please", and never "simply", "easy", or "quickly" in a procedure.
- Don't pre-announce, and don't start consecutive sentences with the same phrase.
- Link with words that say where the link goes.
- Headings carry the point, in sentence case. One h1 per page, no skipped levels.
- Numbered lists for sequences, bullets for everything else. Introduce a list with a complete sentence. Keep items parallel.
- Code goes in code font. UI elements go in bold. Use serial commas. Drop "etc.".

## Make statements load one at a time (STE rules)

- One instruction per sentence. One thought per sentence everywhere else.
- Split instructions longer than about 20 words and other sentences longer than about 25.
- Put the warning or condition before the step it guards.
- Keep "the" and "a".
- Give each word one meaning, and pick one word per action.
- Write procedures as direct commands, never as narration and never in the passive.
- Avoid "-ing" words where you can.

## Leave no sentence open to two readings (Global English)

- Keep words like "only" and "not" next to the word they change.
- Break up long noun strings.
- Make every "it", "they", and "this" point at one obvious thing. Never use "this" or "which" to point at a whole clause.
- Don't drop verbs, or the small words that show structure, such as "that".
- Repeat the article in a series when it prevents a misread. Say which parts "and" or "or" joins.
- Use periods, not semicolons or em dashes. No slashes, and no "(s)". Make text in parentheses a full grammatical unit.
- Call each thing by one name, everywhere. Don't alternate "sample", "specimen" and "replicate" for one thing.
- Skip idioms, colloquialisms, and metaphors. Skip Latin abbreviations such as "e.g." and "i.e.". Latin terms of art such as "in vitro" and "et al." are fine.

## Voice and repo specifics

- Apply the **unslop** skill to every text this skill touches, and run its lint. That skill owns the slop-pattern catalog: AI vocabulary, filler, hedging, formatting tells.
- PR descriptions and commit messages are writing too. Every layer except Diátaxis applies to them. A PR body is a briefing that a reviewer can read in under a minute. Don't paste logs, hash lists, or metric tables. Link them.
- Write real paths. Make every count or tree claim true at the commit that lands it, and include the command that regenerates it.

Adapted from pstack's `technical-writing`. The four layers are upstream. The number, claim and figure-legend rules, and the mapping of paper sections onto Diátaxis modes, are ours.
