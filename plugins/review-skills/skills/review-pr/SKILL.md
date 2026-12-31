---
name: review-pr
description: >
  Use when reviewing a pull request as the reviewer half of a paired, multi-round
  review loop: a PR has been marked ready for review, or its author has answered a
  review and pushed changes. Triggers: "review this PR", "re-review the changes".
  Pairs with request-pr-review (the author half). Requires the `gh` CLI.
---

# review-pr: the reviewer's side

You review a PR that another session wrote. Round 1 is a full review. Later rounds
check only the earlier findings and the new commits, so a one-line fix doesn't
reopen style.

The PR is the record: every finding and verdict goes there.

## How the loop uses GitHub

- **Ready for review starts the loop.** Don't review a draft unless asked.
- **A blocking finding is an inline review thread.** The author replies in it. Only
  you resolve it, once you have confirmed the fix or accepted the rebuttal.
- **An approval covers one commit,** the review's `commit_id`. Any later commit
  needs a new approval, except a merge of the base branch that leaves the PR's own
  changes identical.
- **The verdict is the first line of the review:** `Verdict: approved`,
  `Verdict: changes requested` or `Verdict: user decision needed`. Both sessions
  share one GitHub account, and GitHub doesn't let an account approve its own PR, so
  post every review as `COMMENT`.

The commands use `gh api`, which works in local and cloud sessions. `gh` fills in
`{owner}` and `{repo}` from the checkout; replace the capitalized names.

## Blocking or nit

- **Blocking:** wrong behavior, a security problem, missing tests for new behavior,
  a false statement in docs, or a broken rule from `AGENTS.md`/`CLAUDE.md`, style
  rules included (quote the rule). Cite `file:line`.
- **Nit:** anything else. List nits in the review body, in round 1 only. They never
  hold up approval.

## Round 1

1. Check out the head and note its SHA. That is the commit you review.

   ```bash
   git fetch origin pull/PR/head && git checkout --detach FETCH_HEAD
   git rev-parse HEAD
   ```

2. Dispatch a fresh `general-purpose` subagent over the PR's diff against its base
   branch. If `.claude/agents/` has reviewer agents that fit the change, dispatch
   those too. Checks:
   - logic, security, performance, and tests that fail without the change;
   - every added line against the `AGENTS.md`/`CLAUDE.md` files from the repo root
     down to the changed file;
   - docs and changelog against what the code does;
   - the claim the PR depends on. Run the changed code the way a user or a
     downstream package would meet it, on real data if the claim is about data, and
     look at the output. Rerun the author's evidence on this commit instead of
     trusting the description. Start with the claims that have no evidence beside
     them, then try cases the author didn't. Missing evidence for a change in
     behavior is a blocking finding.
3. Verify each blocking finding yourself, by running the failing case where you can.
4. Check CI on that commit (see CI), then post the review.

If only the user can settle something, such as a product decision or a check on
data you can't reach, post it as a blocking thread that says what is needed.

## Later rounds

Start when the author says the PR is ready for another look.

1. Check out the new head. Read the author's replies
   (`gh api "repos/{owner}/{repo}/pulls/PR/comments?per_page=100"`) and the new
   commits in full file context, not only the hunks.
2. For each open thread, rerun the case that failed or weigh the rebuttal, then
   resolve the thread or reply with what is still wrong.
3. Look for bugs the new commits introduce. Post only blocking findings.
4. Check CI and post a review on the new head.

If the only new commits merge the base branch and the author's comment shows that
the PR's own changes are identical, the approval stands and there is nothing to do.

## CI

```bash
gh api "repos/{owner}/{repo}/commits/SHA/check-runs?per_page=100" \
  --jq '.check_runs[] | [.name, .status, .conclusion] | @tsv'
gh api "repos/{owner}/{repo}/commits/SHA/status?per_page=100" \
  --jq '.statuses[] | [.context, .state] | @tsv'
```

No output from either means that nothing has reported yet or the repo has no CI.
Look for a CI config to tell which.

You can review while CI runs. Approve when one of these holds on the commit you are
approving:

- every check passed;
- none has failed, and GitHub won't merge until the ones still running pass, because
  each is required or a required check waits for it (`needs` in the workflow). The
  review names them;
- the repo has no CI, and the review says so;
- CI has finished and every failure comes from outside the PR. The review names each
  one with the evidence, such as the same failure on the base branch.

A failure the PR causes is a blocking finding. List the required checks with:

```bash
gh api repos/{owner}/{repo}/rules/branches/BASE --jq \
  '.[] | select(.type == "required_status_checks") | .parameters.required_status_checks[].context'
```

This reads rulesets. If it prints nothing, wait for CI to finish.

## Posting a review

Write the review to a file and post it. Leave `comments` empty when nothing blocks.

Keep the body to what the reader can't see elsewhere on the PR: the few runs your
verdict rests on, each with the output that settles it, and what you didn't run that
the claim depends on. "Verified" without the output is a summary, not evidence.
Leave out CI checks that pass, what the threads already say, and the author's
results when yours match, beyond saying that they do.

```json
{
  "commit_id": "SHA",
  "event": "COMMENT",
  "body": "Verdict: changes requested\n\n**Checked:** what you ran and the output that settles it.\n\n**Not checked:** what you only read.\n\nNits:\n- `path:line`: ...",
  "comments": [
    {"path": "src/file.jl", "line": 42, "side": "RIGHT", "body": "What breaks, when, and the output that shows it."}
  ]
}
```

```bash
gh api repos/{owner}/{repo}/pulls/PR/reviews --input review.json
```

GitHub accepts an inline comment only on a line in the diff. For a problem
elsewhere, comment on the changed line that causes it and cite the real location.

List threads and resolve one. In a Claude cloud session:

```bash
gh api repos/{owner}/{repo}/pulls/PR/ccr/review_threads
gh api -X POST repos/{owner}/{repo}/pulls/PR/ccr/comments/COMMENT_ID/resolve
```

In a local session:

```bash
gh api graphql -F owner='{owner}' -F repo='{repo}' -F pr=PR -f query='
  query($owner:String!,$repo:String!,$pr:Int!){repository(owner:$owner,name:$repo){
    pullRequest(number:$pr){reviewThreads(first:100){nodes{
      id isResolved path comments(first:1){nodes{databaseId body}}}}}}}'
gh api graphql -f id=THREAD_ID -f query='
  mutation($id:ID!){resolveReviewThread(input:{threadId:$id}){thread{isResolved}}}'
```

## Waiting for the author

Tell the author's session that the review is up if you can message it. Leave PR
notifications to the author: in a Claude cloud session a PR's events go to one
session only, so subscribing takes them away from the author. Wait for the author's
message, and check the PR for new comments and commits every so often in case none
comes. Stop when the PR is merged or closed.

## When you can't agree

If the author has rebutted a finding twice and you still think it blocks, or you
would be requesting changes a sixth time, stop. Leave the thread open and post a
review that starts with `Verdict: user decision needed`, says what the user must
decide and gives both positions. Tell the user too. Start again when the author
says the user has decided.

## `--once`

Do one round, post the review and stop.
