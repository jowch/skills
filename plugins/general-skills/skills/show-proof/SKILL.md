---
name: show-proof
description: "Prove that a result, analysis, or feature is correct with evidence the user can look at. Use before you report that something works or that a result holds, and when the user asks you to verify or prove it. Also /show-proof."
---

# Show proof

Show the user proof that the work is correct. Proof is something they can look at, such as a plot, a screenshot, a video, or real output next to the expected output. "The code ran" and "the tests pass" are not enough on their own.

If the project has its own verification skill, usually `verify-<project>`, follow it too.

1. **Say what you would see** if the work is correct, and what you would see if it is wrong.
2. **Run the real thing.** Run the code that produced the result, or use the app the way a person would and click through the feature. Don't rewrite the code to check it, and don't write into raw data or committed results.
3. **Collect the proof.**
   - For an analysis, make the plots. Compare the result with something the code didn't produce, such as simulated data with a planted effect, a count taken from the raw files, or a published value.
   - For an app, take screenshots. Record a video when the behavior is a sequence.
   - For a script, keep its output on a real input.
4. **Look at it.** Open every plot, screenshot, and video, and compare it with step 1.
   When the files are large or there are many, use subagents to look at them. Give each one what to look for from step 1, and open the most important ones yourself.

Report a failed check. Never loosen a check to make it pass.

**Reply:** what you verified, with the proof attached or linked. Then say what you could not verify.
