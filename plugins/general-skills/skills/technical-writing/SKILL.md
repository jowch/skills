---
name: technical-writing
description: "Layered technical-writing standard: Diátaxis and Mensh & Kording structure, Gopen & Swan sentence order, Google developer style sentences, STE instruction rules, Global English syntax. Use when writing or reviewing docs, readmes, written reports, methods, PR descriptions, or commit messages."
---

# Technical writing

Write so a tired colleague understands on the first read.

- Cut every word that does no work.
- Use the short, everyday word: "use", not "utilize".
- When a rule makes a sentence worse, fix the sentence another way or leave it alone.
- Write the real symbol, file, flag, or command name, not a synonym or a description of it.
- Don't invent jargon. Use the words a colleague would say out loud. Say what a named pattern means the first time.

## Vary the rhythm

- Mix sentence lengths. Split the sentence that carries two thoughts. Keep the long sentence that carries one.
- Have a view in explanation. Keep reference dry.
- Be specific. Not "batch effects can cause issues" but "the second sequencing run lowered every library size by 30%".

## Pick the mode first (Diátaxis)

One document, one mode. Don't mix modes. Split and link instead.

- **Tutorial: learning by doing.** Say what the learner will build. Every step produces a visible result, and you say what they should see. Explanation gets one clause and a link.
- **How-to: steps to a goal.** Solve the reader's problem. Assume competence. Action only. Allow forks. Name the guide by the task.
- **Reference: facts for lookup.** Only describe. Be dry, complete, and sure. Mirror the structure of the thing described.
- **Explanation: understanding and why.** One bounded topic. Give context: design decisions, history, constraints, alternatives. Opinion is allowed here and in a report's conclusion, and nowhere else.

A written report, such as a markdown file on the results of an experiment or analysis, is none of these. Structure it as below.

## Structure a report (Mensh & Kording)

- Make one central point. Say it in the title and the first paragraph.
- Each paragraph makes one point, stated in its first sentence.
- Give context, then content, then conclusion. Do this for the whole report, each section, and each paragraph.

## Order each sentence for the reader (Gopen & Swan)

- Start a sentence with what the reader already knows, usually what the last sentence ended on. End it with the new or important information.
- Put the verb right after its subject.

## Write sentences to the reader (Google developer style)

- In docs, talk to the reader as "you", in the present tense. In reports, write what was done and found in the past tense, and established facts in the present tense.
- Say who does what. Passive is fine only when the actor is unknown or beside the point.
- Write instructions as commands. Put the condition or warning before the instruction, and the common case first.
- No buzzwords, no figurative language, no "please", and never "simply", "easy", or "quickly" in a procedure.
- In docs, describe how the thing works, not how it changed or will change. Cut "new", "now", "currently", and "no longer". Release notes, PR descriptions, and commit messages are the exception.
- Don't start consecutive sentences with the same phrase.
- Link with words that say where the link goes.
- Headings carry the point, in sentence case. One h1 per page, no skipped levels.
- Numbered lists for sequences, bullets for everything else. Introduce a list with a complete sentence. Keep items parallel.
- Code goes in code font. UI elements go in bold. Use serial commas. Drop "etc.".

## Make statements load one at a time (STE rules)

- One instruction per sentence. One thought per sentence everywhere else.
- Split instructions longer than about 20 words and other sentences longer than about 25.
- Keep "the" and "a".
- Give each word one meaning, and pick one word per action.
- Avoid "-ing" words where you can.

## Leave no sentence open to two readings (Global English)

- Keep words like "only" and "not" next to the word they change.
- Break up long noun strings.
- Make every "it", "they", and "this" point at one obvious thing. Never use "this" or "which" to point at a whole clause.
- Don't drop verbs, or the small words that show structure, such as "that".
- Repeat the article in a series when it prevents a misread. Say which parts "and" or "or" joins.
- Use periods, not semicolons or em dashes. No slashes, and no "(s)". Make text in parentheses a full grammatical unit.
- Call each thing by one name, everywhere.
- Skip idioms, colloquialisms, Latin abbreviations, and metaphors.

## Voice and repo specifics

- Apply the **unslop** skill to every doc this skill touches. That skill owns the slop-pattern catalog: AI vocabulary, filler, hedging, formatting tells.
- PR descriptions and commit messages are writing too. Every layer except Diátaxis and the report structure applies to them. A PR body is a briefing that a reviewer can read in under a minute. Do not paste logs, SHA lists, or metric tables. Link them.
- Write real paths. Make every count or tree claim true at the commit that lands it, and include the command that regenerates it.
