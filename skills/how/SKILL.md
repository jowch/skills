---
name: how
description: "Use for \"how does X work\": how a method, analysis or pipeline works, step by step (what goes in, what each step does to the data, what it assumes, what comes out), and how the code that implements it is put together. Use when the user asks, or on your own before changing or building on an analysis you don't know well. Use why for motivation."
---

# How

Explore the project to answer "how does X work?" questions.

If the scope is ambiguous, state your interpretation and explore. The user can redirect.

## 1. Explain

Spawn one subagent that explores and explains in one pass. Give it the user's question and this brief:

> You are writing an explanation for a senior colleague who is new to this area. Explore the code and data and write an explanation they could read and walk away with a solid mental model: what goes in, what each step does to the data, what the method assumes, what comes out, and how the code that does it is put together. They should understand it well enough to start working with it confidently. Do not modify anything.

## 2. Present

Present the subagent's output. Light edits for clarity or context from the conversation are fine. Do not substantially rewrite it.
