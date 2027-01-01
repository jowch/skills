# Changelog

Each plugin has its own version, so each has its own section here. The newest version
comes first. Changes before `research-skills` 0.1.0 are not listed.

## general-skills

### 0.3.0 (2027-01-01)

- Added writing guidance for Claude Opus 5: answer first, no account of the work, no
  commentary. A hook loads it when a session starts on Opus 5 or switches to it, so
  there is nothing to invoke. Other models are told to ignore it, or never see it.

### 0.2.0 (2026-12-31)

- Added `show-proof`. Before an agent reports that work is correct, it shows you
  evidence you can look at, such as plots, screenshots, video, or real output.
- Shortened `correct`, `how`, and `teach`. They do the same jobs with fewer fixed steps.
- `correct` no longer keeps a table of rules in `CLAUDE.md`.

### 0.1.1 (2026-12-31)

- `technical-writing` tells the agent to describe how a thing works, not how it
  changed.

### 0.1.0 (2026-12-31)

- First version, with six skills that were in `research-skills` 0.1.0: `correct`,
  `how`, `teach`, `technical-writing`, `unslop`, and `why`.

## research-skills

### 0.3.0 (2026-12-31)

- Removed `maintain-verification-skill`. Use `create-verification-skill` to update an
  existing verification skill.
- `create-verification-skill` covers app features as well as analyses, and no longer
  prescribes a file layout.
- Shortened `keep-a-decision-log`. The log's columns and `log.sh` are unchanged.

### 0.2.0 (2026-12-31)

- Moved `correct`, `how`, `teach`, `technical-writing`, `unslop`, and `why` to
  `general-skills`. Install `general-skills` to keep them.

### 0.1.0 (2026-12-04)

- First release, with eleven skills: `correct`, `create-verification-skill`, `how`,
  `keep-a-decision-log`, `maintain-verification-skill`, `presenting-results`,
  `scientific-figures`, `teach`, `technical-writing`, `unslop`, and `why`.

## review-skills

Versions before 2.4.0 were published from
[jowch/review-skills](https://github.com/jowch/review-skills).

### 2.4.0 (2026-12-31)

- Moved to this repository. To switch, uninstall `review-skills@review-skills` and
  install `review-skills@jowch-skills`. If a project's instructions link to the old
  `coordinate-pr-review` file, use the link under [Setup](README.md#setup).

### 2.3.0 (2026-12-29)

- PR descriptions put each claim next to its evidence and list what was not checked.
- Reviewers start with the claims that have no evidence.

### 2.2.2 (2026-12-29)

- Reviews open with the verdict. Reviews, replies, and requests for another look are
  shorter.

### 2.2.1 (2026-12-29)

- Before marking a PR ready, the author reruns evidence that a later commit made stale.

### 2.2.0 (2026-12-27)

- The author can turn on auto-merge once the latest commit is approved.
- An approval still counts after a merge of the base branch that leaves the PR's own
  changes identical.
- The reviewer can approve while required checks are still running.

### 2.1.0 (2026-12-27)

- Added `coordinate-pr-review`, for a session that starts the reviewer and connects it
  to the author.

### 2.0.0 (2026-12-27)

- The author and reviewer must both use 2.x. A 1.x session can't read the signals of a
  2.x session.
- The author opens the PR as a draft. Marking it ready for review starts the loop.
- An approval covers one commit. It replaces the `done=true` marker and the wait after
  approval.
- Blocking findings are inline review threads that only the reviewer resolves.
- The author shows evidence that the change works, and the reviewer reruns it.
- Both sides check CI.
- The reviewer can end the loop with `Verdict: user decision needed`.
- The author merges without asking you if the project's instructions allow it. In 1.x it
  always asked first.
- The commands work in Claude cloud sessions.

### 1.1.1 (2026-11-23)

- Breaking a rule in `AGENTS.md` or `CLAUDE.md` is a blocking finding, style rules
  included.

### 1.1.0 (2026-05-18)

- After an approval, the author can fix remaining nits and get another review before
  the loop ends.

### 1.0.0 (2026-05-17)

- First version, with `review-pr` and `request-pr-review`.
