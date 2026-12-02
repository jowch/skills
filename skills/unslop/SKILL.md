---
name: unslop
description: Cut AI tells from any writing, including research reports, methods, results, figure legends, READMEs and PR descriptions. Ships a lint for the mechanical rules. Use for /unslop, when editing or reviewing prose, or as the final pass on anything another writing skill produced.
---

# Unslop

Edit text to remove AI patterns. Run the lint first, fix what it finds, then read for the rules it cannot check. Preserve meaning and match the intended tone.

```bash
python3 scripts/unslop.py report.md        # or: ... | python3 scripts/unslop.py -
```

It exits non-zero on any finding, so it can gate a commit. It reads a paragraph at a time, treating each list item, table row and heading as its own, and skips code, math, URLs and HTML comments. Wrap text that quotes slop on purpose, such as a style guide, in `<!-- unslop: off -->` and `<!-- unslop: on -->`. Rules marked *(lint)* are checked in full. Rules marked *(lint, partial)* are checked for the forms named, and you check the rest. It does not check landscape, enhance, substrate, vector, surface or scaffold, because a regex can't tell the term from the metaphor. Check those by eye.

Rule numbers are stable ids that other skills cite. A removed rule leaves a gap.

3. No trailing "-ing" phrases that add no fact ("highlighting...", "ensuring...").
5. No vague attributions ("experts believe", "studies show"). Cite the source or delete.
<!-- unslop: off -->
7. *(lint, partial)* No AI vocabulary: additionally, crucial, delve, foster, pivotal, showcase, testament, underscore, vibrant. The lint skips capitalised "Foster" (a surname) and "underscore" (a character). "Landscape" and "enhance" are slop as metaphors and fine as terms (fitness landscape, enhanced chemiluminescence).
8. *(lint, partial)* Say "is" or "has", not "serves as", "stands as", "boasts", "features". The lint skips "features", which is also a noun (gene features).
9. *(lint)* No "not just X, but Y". State the point.
10. Don't force ideas into threes.
11. One name per thing. Repeat it.
12. No "from X to Y" unless X and Y sit on a real scale.
13. *(lint, partial)* No em dashes, en dashes, or hyphens used as dashes, and no parentheses in their place. Use a period or a comma. The lint checks em dashes, spaced en dashes and spaced double hyphens. A spaced single hyphen is often a minus (ΔCt = Ct(target) - Ct(reference)), so check those by eye. An unspaced en dash in a range (10–20 µM) or a compound name (Michaelis–Menten) is not a dash.
14. A colon goes before a list or an example, never mid-sentence as a connector.
15. Don't bold every proper noun or acronym.
16. No bold label and colon that restates its line ("**Performance:** Performance improved..."). A bold lead-in that ends in a period and adds new detail is fine.
17. Sentence case headings.
18. *(lint, partial)* No decorative emojis. The lint checks pictographs. Symbols such as ♀, ♂ and ✓ are left alone.
19. *(lint)* Straight quotes.
20. *(lint)* No chatbot phrases ("I hope this helps!", "Let me know if...").
22. *(lint)* No praise or agreement openers. Respond directly.
23. *(lint)* Cut filler. "In order to" becomes "to". Delete "it is important to note that".
24. *(lint)* One hedge at most. If the uncertainty matters, give it as a number: an interval, an n, a replicate count.
25. No generic conclusions. State specific plans or facts.
26. No abstract metaphor nouns: wedge, nexus, primitive, harness, paradigm, ratchet, north star, flywheel. Substrate, vector, surface and scaffold are slop as metaphors and correct as terms (enzyme substrate, viral vector, protein scaffold). Use the concrete word.
27. Say what it does, not how it feels. Name the mechanism or the number. Cut a sentence that could appear unchanged in another project's report.
28. One idea per sentence. Split a sentence the reader has to reread.
29. Active voice. Name the actor unless it is unknown or doesn't matter.
30. Cut adverbs or use a stronger verb. Give the number.
31. *(lint, partial)* Use the plain word: "use", not "utilize" or "leverage". The lint flags "leverage" before a determiner such as the, our or existing. Leverage as the regression term is fine.
32. No metaphor, aphorism, personified code, or figurative verb where a literal phrase exists.
33. Write whole sentences with their articles and verbs. Spell out arrows and abbreviations.
34. *(lint)* "Significant" means a statistical test passed. Name the test or give p or q in the same sentence, or say "large" and give the effect size. "Significant figures" is fine.
<!-- unslop: on -->

Adapted from pstack's `unslop` (MIT). See NOTICE.
