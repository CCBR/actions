# review-docker-readme-pr

**`review-docker-readme-pr`** - Review a Docker image README PR opened
by build-docker: approve and merge when only image README files changed,
otherwise request a human reviewer

After pushing a new image, the [build-docker](./build-docker) action
opens a pull request titled `docs: 🤖 update readme for <image>` that
adds or updates the image’s `<tag>.README.md` file next to its
Dockerfile. `build-docker` tries to approve and merge this PR itself,
but the merge can fail, e.g. when parallel builds merge README PRs at
the same time. This action reviews these PRs so that none are left open.

The action verifies that:

1.  The PR was opened by a bot and its title starts with
    `docs: 🤖 update readme for`.
2.  The head branch is in the same repository (not a fork).
3.  The PR targets the repository’s default branch.
4.  Every changed file is an added or modified `<tag>.README.md` file.
    The repository’s own `README.md` files do not count.

When all conditions are satisfied the action:

- Approves the PR at its current head commit as the token’s actor
  (typically CCBR-bot), unless it is already approved there.
- Squash-merges the PR immediately. If the merge fails, it enables
  squash auto-merge instead. If that also fails, it posts a comment with
  the error.

When any condition is **not** satisfied the action:

- Posts a comment listing which conditions were not met.
- Requests a human reviewer, resolved in this order:
  1.  the `reviewer` input, if provided;
  2.  otherwise, the owner(s) of the first changed file per the repo’s
      `CODEOWNERS` file (checked at the repo root, `.github/`, and
      `docs/`);
  3.  otherwise, the most recent human (non-bot, non-Copilot) committer
      to that file.

Comments include a hidden marker for the PR’s head commit, so the action
doesn’t post the same comment again when it re-scans an unchanged PR.
Set `force-review` to `true` to re-submit the approval, comments, and
reviewer request anyway. It defaults to `false`.

## Usage

Generate a CCBR-bot token first (using
`actions/create-github-app-token`) so that the approval and merge are
performed as CCBR-bot. The workflow and GitHub App token must allow
`contents: write`, `pull-requests: write`, and `issues: write`. The
GitHub App installation must have these repository permissions as well.

`build-docker` often opens README PRs with the default `GITHUB_TOKEN`,
and [PRs opened with `GITHUB_TOKEN` do not trigger `pull_request`
workflows](https://docs.github.com/en/actions/concepts/security/github_token#when-github_token-triggers-workflow-runs).
So in addition to `pull_request` events, trigger the review on
`workflow_run` when your Docker build workflows complete, and scan all
open README PRs. Review one PR at a time (`max-parallel: 1`) so that the
merges don’t conflict with each other.

### Example

```yaml
name: review-docker-readme-pr

on:
  pull_request:
    types:
      - opened
      - review_requested
      - synchronize
  workflow_run:
    workflows:
      - build-docker-auto
      - build-docker-dispatch
      - build-docker-manual
    types:
      - completed
  workflow_dispatch:

permissions:
  contents: write
  issues: write
  pull-requests: write

jobs:
  find-docker-readme-prs:
    if: github.event_name != 'pull_request'
    runs-on: ubuntu-latest
    outputs:
      pr-numbers: ${{ steps.search.outputs.pr-numbers }}
    steps:
      - id: search
        env:
          GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}
        run: |
          pr_numbers=$(gh pr list --repo "${{ github.repository }}" --state open \
            --json number,title,author \
            --jq '[.[] | select(.title | startswith("docs: 🤖 update readme for")) | select(.author.is_bot)] | map(.number)')
          echo "pr-numbers=${pr_numbers}" >> "$GITHUB_OUTPUT"

  review-docker-readme-pr:
    needs: [find-docker-readme-prs]
    runs-on: ubuntu-latest
    container: nciccbr/ccbr_actions:latest
    if: >
      always() &&
      (
        (
          github.event_name == 'pull_request' &&
          startsWith(github.event.pull_request.title, 'docs: 🤖 update readme for') &&
          (
            github.event.pull_request.user.type == 'Bot' ||
            (github.event.action == 'review_requested' && github.event.requested_reviewer.login == 'ccbr-bot[bot]')
          )
        ) ||
        (needs.find-docker-readme-prs.result == 'success' && needs.find-docker-readme-prs.outputs.pr-numbers != '[]')
      )
    strategy:
      fail-fast: false
      max-parallel: 1
      matrix:
        pr-number: ${{ github.event_name == 'pull_request' && fromJson(format('[{0}]', github.event.pull_request.number)) || fromJson(needs.find-docker-readme-prs.outputs.pr-numbers) }}
    steps:
      - uses: actions/create-github-app-token@v3
        id: generate-token
        with:
          client-id: ${{ vars.CCBR_BOT_CLIENT_ID }}
          private-key: ${{ secrets.CCBR_BOT_PRIVATE_KEY }}
      - uses: CCBR/actions/review-docker-readme-pr@main
        with:
          github-token: ${{ steps.generate-token.outputs.token }}
          pr-number: ${{ matrix.pr-number }}
```

See also [pre-review-pr.yml](./examples/pre-review-pr.yml).

## Inputs

- `github-token`: GitHub API token (e.g. a CCBR-bot token generated with
  actions/create-github-app-token). **Required.**
- `pr-number`: Pull request number to review. **Required.**
- `repo`: Repository full name (e.g. CCBR/Dockers2). **Required.**
  Default: `${{ github.repository }}`.
- `reviewer`: GitHub username to request as reviewer when the PR
  requires human review.
- `force-review`: Re-submit the review, comments, and reviewer request
  even when they were already made for the current head commit. Default:
  `false`.
- `ccbr-actions-version`: The version of CCBR/actions to install when
  running outside the ccbr_actions container (branch, tag, or ‘latest’).
  **Required.** Default: `latest`.
- `python-version`: Python version to use. **Required.** Default:
  `3.14`.
