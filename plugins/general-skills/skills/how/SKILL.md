---
name: how
description: "Use for \"how does X work\" about a method, analysis or pipeline. Use when the user asks, or on your own before changing or building on an analysis you don't know well. Use why for motivation."
---

# How

Explain how the method, analysis, or pipeline works, from its code and data. If the question is ambiguous, say how you read it and go on.

Spawn one subagent with the user's question and this brief:

> Explain this to a senior colleague who is new to it. Read the code and data. Say what goes in, what each step does to the data, what the method assumes, what comes out, and how the code is organized. The colleague should be able to start working with it from your explanation. Do not modify anything.

Give the user the subagent's explanation. Edit it for clarity or context, but don't rewrite it.
