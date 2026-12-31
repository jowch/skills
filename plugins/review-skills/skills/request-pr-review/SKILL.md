---
name: request-pr-review
description: >
  Use when you are the author of a pull request and want it reviewed over one or
  more rounds: you have a branch ready to open as a PR, or a review to answer.
  Triggers: "open a PR and get it reviewed", "respond to the review". Pairs with
  review-pr (the reviewer half). Requires the `gh` CLI.
---

# request-pr-review: the author's side

You own the branch. A separate session reviews it with `review-pr`. Verify each
finding before acting on it, and push back when the reviewer is wrong.

The PR is the record: every answer to a finding goes there.

## How the loop uses GitHub

- **Ready for review starts the loop.** Keep the PR a draft until you would merge it.
- **A blocking finding is an inline review thread.** Reply in the thread. The
  reviewer resolves it, not you.
- **An approval covers one commit,** the review's `commit_id`. Any later commit
  needs a new approval, except a merge of the base branch that leaves the PR's own
  changes identical.
- **The verdict is the first line of the review:** `Verdict: approved`,
  `Verdict: changes requested` or `Verdict: user decision needed`. It counts only
  from the GitHub account that both sessions share, because on a public repo anyone
  can post a review.

The commands use `gh api`, which works in local and cloud sessions. `gh` fills in
`{owner}` and `{repo}` from the checkout; replace the capitalized names.

## Open the PR

1. Run the project's checks locally and push the branch.
2. Run the changed code the way a user would, with the project's verification skill
   if it has one, and look at the output yourself. Then write the PR body, with each
   claim next to its evidence:

   ```markdown
   What changes for the user, and why.

   **Evidence**
   - A claim this PR makes: what you ran, on which commit, and the output that
     settles it.
   - A rule a test protects: what you broke, and the test that then failed.

   **Not checked:** what you didn't run or try.
   ```

   If a claim has nothing beside it, check it or move it to "Not checked". Good
   evidence is a bug reproduced before the change and gone after it, a plot or
   screenshot, or numbers from real data. "Tests pass" is a summary, and CI already
   says it. If you can't attach an image, give the command that makes it and say what
   it shows. Leave out what the diff already shows.

   A PR that changes no behavior, such as docs or a refactor, needs only a line on
   how you know that. Keep secrets, private paths and unpublished data out of the
   PR: describe the result and where the user can find the output.
3. Open a draft, unless the branch already has a PR:

   ```bash
   gh api repos/{owner}/{repo}/pulls -f title='TITLE' -f head='BRANCH' \
     -f base='BASE' -F body=@body.md -F draft=true
   ```

4. Fix any CI failure on the draft. If a commit since your evidence changed code it
   ran, rerun that part and update the PR body. Then mark the PR ready. In a Claude
   cloud session:

   ```bash
   gh api -X POST repos/{owner}/{repo}/pulls/PR/ccr/ready_for_review
   ```

   In a local session, run `gh pr ready PR`.
5. Some projects run full CI only on ready PRs. Watch that run and fix what fails
   without waiting for the reviewer to report it.
6. Get a reviewer session started: ask whoever starts sessions in your setup, and
   pass on what the user asked for in the user's own words. Otherwise give the user
   the PR link and say to run `review-pr` on it.

## CI

```bash
gh api "repos/{owner}/{repo}/commits/SHA/check-runs?per_page=100" \
  --jq '.check_runs[] | [.name, .status, .conclusion] | @tsv'
gh api "repos/{owner}/{repo}/commits/SHA/status?per_page=100" \
  --jq '.statuses[] | [.context, .state] | @tsv'
```

No output from either means that nothing has reported yet or the repo has no CI.
Look for a CI config to tell which.

Before you ask for another look, make CI green on the new head. If a check fails
for a reason outside the PR, say so in your comment with the evidence, such as the
same failure on the base branch.

## Answer a review

1. Read `reference/feedback-triage.md` before the first round.
2. Read the review body and its threads:

   ```bash
   gh api "repos/{owner}/{repo}/pulls/PR/reviews?per_page=100"
   gh api "repos/{owner}/{repo}/pulls/PR/comments?per_page=100"
   ```

3. Check each finding against the code. Fix it, or decide why not. The reviewer's
   suggested fix can be wrong too.
4. Reread your own fix as a reviewer would, and run the project's checks. Fixes
   are a common source of new blocking findings.
5. Commit with a subject that says what changed, push, and wait for CI.
6. Reply in each thread in a line or two: the commit and what the failing case now
   prints, or why you disagree and the evidence for that:

   ```bash
   gh api repos/{owner}/{repo}/pulls/PR/comments/COMMENT_ID/replies -F body=@reply.md
   ```

7. Post one PR comment that asks for another look at the new head. Add only what the
   threads don't say, such as why you left a nit:

   ```bash
   gh api repos/{owner}/{repo}/issues/PR/comments -F body=@comment.md
   ```

Fix the nits worth fixing in the same push as the blocking findings. After an
approval, any push costs another round, so make one only for a nit that is worth
it, and answer the rest in a comment.

## Waiting for the reviewer

Tell the reviewer's session that the PR is ready for another look if you can
message it. Subscribe to PR notifications if your session has them; the reviewer
leaves them to you. Also check the PR for new reviews every so often, since a
notification can be missed. Stop when the PR is merged or closed.

## Merge

The PR can merge when all of these hold:

- the latest verdict is `approved` and covers the current head, or the only commits
  since are base merges that kept it (see below). Replies in threads
  are also listed as reviews, so read the verdict with this:

  ```bash
  me=$(gh api repos/{owner}/{repo}/pulls/PR --jq .user.login)
  gh api "repos/{owner}/{repo}/pulls/PR/reviews?per_page=100" \
    --jq ".[] | select(.user.login == \"$me\") | .commit_id as \$c
      | .body | first(scan(\"(?m)^Verdict: .*\")) | [\$c, .] | @tsv" | tail -1
  ```

- no review thread is open. In a Claude cloud session:

  ```bash
  gh api repos/{owner}/{repo}/pulls/PR/ccr/review_threads \
    --jq '.[] | select(.resolved | not)'
  ```

  In a local session:

  ```bash
  gh api graphql -F owner='{owner}' -F repo='{repo}' -F pr=PR -f query='
    query($owner:String!,$repo:String!,$pr:Int!){repository(owner:$owner,name:$repo){
      pullRequest(number:$pr){reviewThreads(first:100){nodes{isResolved path line}}}}}' \
    --jq '.data.repository.pullRequest.reviewThreads.nodes[] | select(.isResolved | not)'
  ```

- CI passed on that commit, or the repo has no CI.

Lists return the oldest first, 100 to a page. If you get 100, read `&page=2` too.

Who merges is the project's rule. If its instructions let you merge once review and
CI pass, merge. If they don't say, or a check is failing for a reason outside the
PR, give the user the PR link and ask.

```bash
gh api -X PUT repos/{owner}/{repo}/pulls/PR/merge -f sha=HEAD_SHA -f merge_method=METHOD
```

`METHOD` is `squash`, `merge` or `rebase`, whichever the project uses.

`HEAD_SHA` is the commit you just checked. Always pass it, so GitHub refuses the
merge if the head has moved.

If the latest commit is approved while checks are still running, you can turn on
auto-merge instead of waiting. It waits only for the required checks and the jobs
they depend on. In a Claude cloud session:

```bash
gh api -X PUT repos/{owner}/{repo}/pulls/PR/ccr/auto_merge -f merge_method=METHOD
gh api -X DELETE repos/{owner}/{repo}/pulls/PR/ccr/auto_merge
```

If GitHub refuses because the PR can already merge, use the merge command above. In
a local session, run the first of these to turn it on, which merges at once if the
PR can already merge, and the second to turn it off:

```bash
gh pr merge PR --auto --METHOD --match-head-commit HEAD_SHA
gh pr merge PR --disable-auto
```

Turn auto-merge off before you push a commit that needs a new approval, because it
stays on and would merge that commit without one.

If the base branch has moved and the project requires an up-to-date branch, merge it
in locally. Before you push, compare the PR's own changes at the approved commit and
at the merge:

```bash
git fetch origin BASE
for c in APPROVED_SHA HEAD; do
  git diff "$(git merge-base origin/BASE $c)" $c | git patch-id --verbatim
done
```

If the first hash on each line matches, the approval stands: push, and post both
lines in a PR comment. CI still has to pass on the new commit. If they differ, for
example after resolving a conflict in the PR's own lines, ask for another look.

## When you can't agree

The reviewer ends the loop with `Verdict: user decision needed`. Stop pushing and
ask the user to decide, giving both positions. Then carry out the decision, record
it in the thread and ask for another look.

## `--once`

Open the PR if there is none. If a review is waiting, answer it. Then stop.
