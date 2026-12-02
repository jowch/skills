#!/usr/bin/env python3
"""Flag the unslop rules a regex can check with few false alarms.

    unslop.py FILE [FILE ...]     lint Markdown or plain text files
    unslop.py -                   lint stdin

Prints `path:line:col: rule N: message: "match"` per finding. Exit 0 when
clean, 1 on any finding, 2 on a usage error or an unreadable file.

Text is linted a paragraph at a time, so a sentence wrapped across lines is
seen whole. Skipped: fenced code blocks, inline `code`, $math$, URLs, HTML
comments, and anything between `<!-- unslop: off -->` and `<!-- unslop: on -->`.
Rule numbers match SKILL.md, which says what each rule leaves to the eye.
"""
import bisect
import re
import sys

I = re.I
RULES = [
    (7, re.compile(r"\b(?:additionally|crucial(?:ly)?|delv(?:e|es|ed|ing)|pivotal|"
                   r"showcas(?:e|es|ed|ing)|testament|vibrant)\b|\bfoster(?:s|ed|ing)?\b", I),
     "AI vocabulary; use the plain word or cut it"),
    (8, re.compile(r"\b(?:serv(?:e|es|ed|ing)|stand(?:s|ing)?|stood) as\b|\bboasts?\b", I),
     'say "is" or "has"'),
    (9, re.compile(r"\bnot (?:just|only|merely)\b[^.]{1,80}?\bbut(?: also)?\b", I),
     "state the point instead of 'not just X, but Y'"),
    (13, re.compile(r"—|\s–\s|\s--\s"),
     "dash used as punctuation; use a period or a comma"),
    (18, re.compile("[\U0001F300-\U0001FAFF✅✨❌⭐]"),
     "decorative emoji"),
    (19, re.compile("[‘’“”]"),
     "curly quote; use straight quotes"),
    (20, re.compile(r"\b(?:I hope this helps|let me know if|feel free to|happy to help)\b", I),
     "chatbot phrase"),
    (22, re.compile(r"(?:^|[.!?]\s+)(?:great question|you'?re (?:absolutely )?right|absolutely!|certainly!)", I),
     "praise or agreement opener; respond directly"),
    (23, re.compile(r"\b(?:in order to|it is important to note that|it(?: is|'s) worth noting(?: that)?|"
                    r"it should be noted that|due to the fact that)\b", I),
     "filler; cut it"),
    (31, re.compile(r"\butili[sz](?:e|es|ed|ing|ation)\b|\bleverag(?:es|ed|ing)\b|"
                    r"\bleverage (?=(?:the|our|this|these|that|a|an|its|their|existing)\b)", I),
     'use the plain word: "use"'),
]
# The foster alternative must not match the surname in a citation.
FOSTER_SURNAME = re.compile(r"^Foster")
HEDGE = re.compile(r"\b(?:may|might|possibly|potentially|perhaps|arguably|seems? to|appears? to)\b", I)
SIGNIFICANT = re.compile(r"\b(?:significant(?:ly)?|significance)\b(?! (?:figures?|digits?)\b)", I)
STATISTIC = re.compile(r"\b[pq]\s*[<=>≤]|\b[pq][- ]?values?\b|\bFDR\b|\bp[- ]?adj|\bt-test|"
                       r"\bpermutation|\bANOVA\b|\bWilcoxon|Mann.Whitney|\bchi.squared?|χ|"
                       r"\bt\(|\bF\(", I)
SENTENCE = re.compile(r"\S.*?(?:[.!?]+(?=\s|$)|$)")
MASK = re.compile(r"`[^`]*`|\$(?!\d)[^$]+\$|https?://\S+|<!--.*?-->", re.S)
FENCE = re.compile(r"^\s*(?:```|~~~)")
ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")       # starts a new paragraph
SINGLE = re.compile(r"^\s*(?:\||#)")                 # table row or heading: its own paragraph
OFF, ON = re.compile(r"<!--\s*unslop:\s*off\s*-->"), re.compile(r"<!--\s*unslop:\s*on\s*-->")


def paragraphs(lines):
    """Yield (text, starts) per paragraph: lines joined by spaces, and the
    offset in text where each source line begins, paired with its line number."""
    buf, starts, off = [], [], False
    in_fence = False

    def flush():
        if buf:
            yield " ".join(buf), list(starts)
        buf.clear()
        starts.clear()

    for no, raw in enumerate(lines, 1):
        line = raw.rstrip("\n")
        if OFF.search(line):
            off = True
        if ON.search(line):
            off = False
            yield from flush()
            continue
        if FENCE.match(line):
            in_fence = not in_fence
            yield from flush()
            continue
        if in_fence or off or not line.strip():
            yield from flush()
            continue
        if ITEM.match(line) or SINGLE.match(line):
            yield from flush()
        pos = sum(len(b) + 1 for b in buf)
        starts.append((pos, no))
        buf.append(line)
        if SINGLE.match(line):
            yield from flush()
    yield from flush()


def lint(lines):
    """Yield (line_no, col, rule, message, match) for each finding."""
    for text, starts in paragraphs(lines):
        text = MASK.sub(lambda m: " " * len(m.group(0)), text)
        offsets = [s for s, _ in starts]

        def where(i):
            k = bisect.bisect_right(offsets, i) - 1
            return starts[k][1], i - starts[k][0] + 1

        for rule, rx, msg in RULES:
            for m in rx.finditer(text):
                if rule == 7 and FOSTER_SURNAME.match(m.group(0)):
                    continue
                yield (*where(m.start()), rule, msg, m.group(0).strip())
        for s in SENTENCE.finditer(text):
            sentence = s.group(0)
            if len(HEDGE.findall(sentence)) > 1:
                yield (*where(s.start()), 24,
                       "more than one hedge; keep one, or give the number", sentence.strip())
            if not STATISTIC.search(sentence):
                for m in SIGNIFICANT.finditer(sentence):
                    yield (*where(s.start() + m.start()), 34,
                           "'significant' with no test in the sentence; name the test and p, "
                           "or give the effect size", m.group(0))


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 2 if not argv else 0
    found = 0
    for path in argv:
        try:
            lines = sys.stdin.readlines() if path == "-" else open(path, encoding="utf-8").readlines()
        except (OSError, UnicodeDecodeError) as e:
            print(f"unslop: {path}: {e}", file=sys.stderr)
            return 2
        for no, col, rule, msg, match in sorted(lint(lines)):
            print(f'{path}:{no}:{col}: rule {rule}: {msg}: "{match}"')
            found += 1
    if found:
        print(f"{found} finding(s)", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
