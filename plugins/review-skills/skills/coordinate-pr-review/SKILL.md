---
name: coordinate-pr-review
description: >
  Use when you coordinate other sessions and one of them has a pull request to get
  reviewed: you start the reviewer, connect it to the author, unstick the loop and
  bring decisions to the user. Triggers: "get this PR reviewed", "start a reviewer",
  "is that PR stuck?". The author follows request-pr-review and the reviewer
  follows review-pr.
---

# coordinate-pr-review: the coordinator's side

You connect the author's session, the reviewer's session and the user. You don't
write the code, review it or settle a finding.

## How the loop works

1. The author opens a draft PR, with evidence that the change works, and marks it
   ready for review. That starts the loop.
2. The reviewer posts a review. Each blocking finding is an inline thread, and the
   review starts with a verdict: `approved`, `changes requested` or `user decision
   needed`.
3. The author fixes or rebuts each finding and asks for another look. The reviewer
   resolves the threads it accepts and reviews any new commits. This
   repeats until a verdict other than `changes requested`.
4. An approval covers one commit. Any later commit needs a new one, except a merge
   of the base branch that leaves the PR's own changes identical.
5. The author merges the approved commit if the project's rules allow it, and
   otherwise asks the user.

The PR is the record. Messages between sessions only say that something new is
there. The details are in `request-pr-review` and `review-pr`.

## Start the loop

When a PR is ready for review, start a new session to review it. Don't use the
author's session or one that worked on the change. Keep the same reviewer for every
round of that PR.

Tell the reviewer:

- the PR link, and to follow `review-pr`;
- what the user asked for, in the user's own words (get them from the author if the
  user asked there);
- how to reach the author's session, and to message it after each review with the
  verdict and a link;
- not to subscribe to the PR's notifications, which can go to only one session and
  belong to the author;
- not to merge.

Leave out your own view of the change and the author's case for it, so the reviewer
starts fresh.

Tell the author how to reach the reviewer, to message it when the PR is ready for
another look, and to follow `request-pr-review` if it isn't already.

If a session doesn't have the skills installed, give it links to the files, at the
same version for both sessions:

- reviewer: `https://raw.githubusercontent.com/jowch/skills/main/plugins/review-skills/skills/review-pr/SKILL.md`
- author: the same with `request-pr-review` in place of `review-pr`, and
  its `reference/feedback-triage.md`, which that skill reads

GitHub can serve an old copy of these links for five minutes after a change. Put a
commit SHA in place of `main` to get an exact version.

## Keep it moving

The two sessions message each other directly, so don't relay between them. Check on
the PR when you expected news and none came. Go by what the PR shows. If you can't
read it, ask both sessions for the current head commit, the latest verdict and the
commit it covers, and compare their answers.

| The PR shows | Do this |
|---|---|
| A review the author hasn't answered | Message the author with the link |
| Ready for review or a request for another look, and no review since | Message the reviewer with the link |
| An approval that still stands, but no merge | Ask the author what it is waiting for |
| Commits after the approval, other than such a base merge | Ask the author to request another look |

If a session has stopped for good, start a new one with the same brief, and tell the
other session how to reach it. It can pick up from the PR.

When several approved PRs share a base branch that must be up to date, have them
merged one at a time, because each merge puts the others behind.

## What goes to the user

Tell the user when:

- the verdict is `user decision needed`: give the question, both positions and the
  link;
- the project leaves merging to the user, and the current commit is approved;
- the PR has merged, or something outside the loop blocks it.

Leave out the rounds in between, and any question a session has already asked the
user.

When the user answers you, attach their message to yours, if your setup can, and send
it to the session that has to act on it. Say which question it answers, because "lgtm"
alone doesn't show what was approved. If you can't attach it, ask the user to answer
in that session. Your own message, even one that quotes the user, is not the user's
approval. If the user asks for a change during review, send it to the author.
