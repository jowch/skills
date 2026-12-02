#!/usr/bin/env python3
"""Flag the unslop rules a regex can catch without false alarms.

    unslop.py FILE [FILE ...]     lint Markdown or plain text files
    unslop.py -                   lint stdin

Prints `path:line:col: rule N: message: "match"` per finding. Exit 0 when
clean, 1 on any finding, 2 on a usage error or unreadable file.

Skipped: fenced code blocks, inline `code`, $math$, URLs, and HTML comments.
Words with a literal scientific meaning (landscape, enhance, substrate,
vector, surface, scaffold, leverage as a noun) are not linted. Rules that need
judgment stay in SKILL.md. Rule numbers match SKILL.md.
"""
import re
import sys

I = re.I
RULES = [
    (7, re.compile(r"\b(additionally|crucial(ly)?|delv(e|es|ed|ing)|foster(s|ed|ing)?|"
                   r"pivotal|showcas(e|es|ed|ing)|testament|underscor(e|es|ed|ing)|vibrant)\b", I),
     "AI vocabulary; use the plain word or cut it"),
    (8, re.compile(r"\b(serv(e|es|ed|ing)|stand(s|ing)?|stood) as\b|\bboasts?\b", I),
     'say "is" or "has"'),
    (9, re.compile(r"\bnot (just|only|merely)\b[^.]{1,80}?\bbut( also)?\b", I),
     "state the point instead of 'not just X, but Y'"),
    (13, re.compile(r"—|\s–\s|(?<=\S) -{1,2} (?=\S)"),
     "dash used as punctuation; use a period or a comma"),
    (18, re.compile("[\U0001F300-\U0001FAFF☀-➿]"),
     "decorative emoji"),
    (19, re.compile("[‘’“”]"),
     "curly quote; use straight quotes"),
    (20, re.compile(r"\b(I hope this helps|let me know if|feel free to|happy to help)\b", I),
     "chatbot phrase"),
    (22, re.compile(r"(^|[.!?]\s+)(great question|you'?re (absolutely )?right|absolutely!|certainly!)", I),
     "praise or agreement opener; respond directly"),
    (23, re.compile(r"\b(in order to|it is important to note that|it(?: is|'s) worth noting( that)?|"
                    r"it should be noted that|due to the fact that)\b", I),
     "filler; cut it"),
    (31, re.compile(r"\b(utili[sz](e|es|ed|ing|ation)|leverag(es|ed|ing))\b", I),
     'use the plain word: "use"'),
]
HEDGE = re.compile(r"\b(may|might|possibly|potentially|perhaps|arguably|seems? to|appears? to)\b")
SIGNIFICANT = re.compile(r"\b(significant(ly)?|significance)\b", I)
STATISTIC = re.compile(r"\b[pq]\s*[<=>≤]|\bFDR\b|\bp[- ]?adj|\bP\s*[<=>≤]|\bt\(|\bF\(|χ", I)
MASK = re.compile(r"`[^`]*`|\$[^$]+\$|https?://\S+|<!--.*?-->")
FENCE = re.compile(r"^\s*(```|~~~)")


def blank(m):
    return " " * len(m.group(0))


def lint(lines):
    """Yield (line_no, col, rule, message, match) for each finding."""
    in_fence = False
    for no, raw in enumerate(lines, 1):
        if FENCE.match(raw):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        line = MASK.sub(blank, raw.rstrip("\n"))
        for rule, rx, msg in RULES:
            for m in rx.finditer(line):
                yield no, m.start() + 1, rule, msg, m.group(0).strip()
        for sentence in re.finditer(r"[^.!?]+[.!?]?", line):
            hedges = HEDGE.findall(sentence.group(0))
            if len(hedges) > 1:
                yield (no, sentence.start() + 1, 24,
                       "more than one hedge; keep one, or give the number", sentence.group(0).strip())
        if not STATISTIC.search(line):
            for m in SIGNIFICANT.finditer(line):
                yield (no, m.start() + 1, 34,
                       "'significant' with no test on the line; give the test and p, or the effect size",
                       m.group(0))


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 2 if not argv else 0
    found = 0
    for path in argv:
        try:
            lines = sys.stdin.readlines() if path == "-" else open(path, encoding="utf-8").readlines()
        except OSError as e:
            print(f"unslop: {e}", file=sys.stderr)
            return 2
        for no, col, rule, msg, match in sorted(lint(lines)):
            print(f'{path}:{no}:{col}: rule {rule}: {msg}: "{match}"')
            found += 1
    if found:
        print(f"{found} finding(s)", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
