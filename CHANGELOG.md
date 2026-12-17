## actions development version

- Add `review-docker-readme-pr` to automatically approve and merge the Docker image README PRs opened by `build-docker`, and run it from the `pre-review-pr` workflow example. (#285, @kelly-sovacool)
- Document how the `draft-release` and `post-release` workflows work together. (#283, @kelly-sovacool)
- Add downloadable site previews for pull requests in the MkDocs and Quarto workflow examples. (#282, @kelly-sovacool)
- Fix `draft-release` to use the release GitHub marks Latest instead of a newer backport tag. (#281, @kelly-sovacool)
- Fix `draft-release` to accept sequential prereleases, forward prerelease transitions, and promotion to the final release. (#280, @kelly-sovacool)

## actions 0.9.7

- Fix `mkdocs-mike` failing in repositories with only pre-releases; pre-release versions (e.g. `v3.0.0-alpha.1`) are now deployed as `dev` docs. (#277, @kelly-sovacool)

## actions 0.9.6

- Fix `draft-release` failing when GitHub briefly reports a newly dispatched formatter run as not found, and wait up to 30 minutes for slow formatter runs. (#275, @kelly-sovacool)
- Fix `draft-release` failing in repositories without an `auto-format.yml` workflow; formatting is now skipped if the workflow doesn't exist. (#275, @kelly-sovacool)

## actions 0.9.5

- Serialize draft-release workflows across refs to prevent concurrent preparations from overwriting one another. (#271, @kelly-sovacool)
- Wait for the dispatched formatter to succeed before creating release drafts, and make the example auto-format workflow handle dispatches and fail on validation, commit, or push errors. (#271, @kelly-sovacool)
- Prevent a draft release from using a pre-existing tag that points to a different commit. (#270, @kelly-sovacool)
- Prevent post-release cleanup when release metadata is inconsistent or `NEWS` contains an unreleased development heading. (#270, @kelly-sovacool)
- Allow post-release cleanup for R packages using plain-text `NEWS` release headings. (#270, @kelly-sovacool)

## actions 0.9.4

- Fixes to `review-post-release-pr`:
  - Approve release-matching Quarto extension version updates. (#267, @kelly-sovacool)
  - Approve R development version updates in citation metadata. (#268, @kelly-sovacool)

## actions 0.9.3

- Retry `build-docker` README PR merges that fail transiently, approve them with the merge app, and fall back to auto-merge. (#263, @kelly-sovacool)

## actions 0.9.2

- Allow `build-docker` to merge README pull requests using a GitHub App. (#260, @kelly-sovacool)

## actions 0.9.1

- Check `build-docker` image freshness and requested platforms across Docker Hub and GHCR before rebuilding. (#257, @kelly-sovacool)
- Fix `review-pre-commit-pr` to accept pre-commit autoupdates with frozen revision annotations. (#258, @kelly-sovacool)
- Fix `review-post-release-pr` to accept release-matching install references for the repository under review. (#255, @kelly-sovacool)

## actions 0.9.0

- Support Docker Hub and GHCR publishing, multi-platform builds and platform reporting, and root-level Dockerfiles in `build-docker`. (#249, #253, @kelly-sovacool, @Copilot)

## actions 0.8.4

- Allow unambiguous release-matching manifest version bumps in `nextflow.config` during post-release PR review, and clarify comments requesting human review. (#250, @kelly-sovacool, @copilot)

## actions 0.8.3

- Approve pending Actions workflow runs for post-release cleanup PRs, scoped to the current PR head SHA. (#234, @kelly-sovacool, @copilot)
- `review-pre-commit-pr` and `review-post-release-pr`: merge the validated commit directly, or explain why when auto-merge can't be enabled because the PR is already mergeable. (#239, @kelly-sovacool, @copilot)

## actions 0.8.2

- Use GitHub App Client IDs in workflows and composite actions, retaining legacy `app-id` support. (#232, @kelly-sovacool, @copilot)

## actions 0.8.1

- New action: `review-post-release-pr` to automatically review post-release cleanup PRs and approve them (approving pending workflow runs and enabling auto-merge) when the version file was actually bumped and every changed file's new content is a valid, field-specific bump matching an actual release tag, or request a human reviewer otherwise. Approvals are pinned to the validated commit and re-validated if the PR's head changes afterward (e.g. after an `auto-format` push). (#227, @kelly-sovacool, @copilot)
  - Require the PR's `synchronize` event to come from the bot (not just any pusher) before re-running the automatic review, and pass action inputs to the embedded Python scripts via `env:` instead of splicing `${{ inputs.* }}` directly into the script text, in `review-pre-commit-pr` and `review-post-release-pr`. (#227, @kelly-sovacool, @copilot)
- Fix `review-pre-commit-pr` to post a comment instead of requesting changes when a pre-commit.ci autoupdate PR needs human review. (#226, @kelly-sovacool, @copilot)

## actions 0.8.0

### New

- Create `ccbr_actions` docker image and show how to use it in example workflows. (#190, @kelly-sovacool, @copilot)
  - Resolve `GITHUB_WORKSPACE` at runtime and register it as a safe Git directory in container jobs, working around actions/runner#2058 and actions/checkout#1169. (#214, @kelly-sovacool, @copilot)
  - Default composite actions to Python 3.14, matching the `ccbr_actions` container runtime. (#214, @kelly-sovacool, @copilot)
- Allow `draft-release` to handle first-release repos and fail fast on required files. (#179, @kelly-sovacool, @copilot)
- New action: `review-pre-commit-pr` to automatically review pre-commit.ci autoupdate PRs and approve them when only `rev:` version bumps are present, or request a human reviewer otherwise. (#189, @kelly-sovacool, @copilot)
  - Add a `workflow_dispatch` trigger to the `review-pre-commit-pr` example workflow to re-scan and review open pre-commit.ci autoupdate PRs on demand, and skip re-review of already-approved PRs. (#208, @kelly-sovacool, @copilot)
  - Handle case where a moving `vX.Y` tag replaces a more specific `vX.Y.Z` tag pointing at the same commit. (#219, @kelly-sovacool, @copilot)

### Fixes

- Clarify `ccbr-actions-version` behavior for containerized actions and document
  the `CCBR_ACTIONS_VERSION` build argument used by `build-docker`. (#221, @kelly-sovacool, @copilot)
- Fixes for the `draft-release` action:
  - Fix `draft-release` to accept a manually provided version when conventional commits do not determine a version bump. (#213, @kelly-sovacool, @copilot)
  - Fix the `draft-release` example workflow docs (correct typo, Python 3.14, `actions/checkout@v7`) and rename `examples/R-CMD-check.yaml` to `.yml` so it appears in the published examples docs. (#215, @kelly-sovacool)
  - Match the `dev_header` in `draft-release` changelogs case-insensitively so capitalized headers (e.g. `## Development version`) are updated correctly. (#220, @kelly-sovacool, @copilot)
- Set up testing infrastructure for github actions and related fixes: (#216, @kelly-sovacool, @copilot)
  - Includes host/container integration coverage, dry-run support for release actions, actionlint validation, and contract tests for example workflows.
  - Fix container detection in `draft-release`, `post-release`, `changed-files`, `mkdocs-mike`, and `review-pre-commit-pr`: the `CCBR_ACTIONS_DOCKER` variable baked into the `ccbr_actions` image is not visible to the `env` context, so Python/R setup steps (including `cache: pip`, which fails in container jobs) were still running inside the container. Detection now happens in a shell step whose output gates the setup steps. (#216, @kelly-sovacool)
  - Fix `build-docker`: the `push_success` output now reports `false` when pushing is disabled. (#216, @kelly-sovacool, @copilot)
  - Fix `draft-release` and `post-release`: the `dry-run` input rendered as lowercase `true`/`false` in the Python step, raising `NameError`. (#216, @kelly-sovacool, @copilot)
  - New `dry-run` input for `mkdocs-mike` to print the `mike deploy` command instead of deploying the docs website. (#216, @kelly-sovacool)

## actions 0.7.2

- New commands `list-rulesets` and `copy-ruleset`, plus a `copy-ruleset` action, for copying GitHub rulesets between repositories. (#183, @kelly-sovacool, @copilot)
- Fix `build-docker` action: fix bash suffix conditional so an empty suffix (and main) leaves the docker tag unchanged. (#199, @kelly-sovacool)

## actions 0.7.1

- Fix `draft-release` to preserve custom keys in `CITATION.cff` in R packages. (#180, @kelly-sovacool)

## actions 0.7.0

- Add R package-aware release handling to `draft-release` and `post-release`. (#170, @kelly-sovacool, @copilot)
- Update example workflows to limit concurrency which saves runtime. (#172, @kelly-sovacool)
- Bump actions versions.
- Minor documentation improvements.
- Use the CCBR-bot as the committer in `auto-format` so changes will trigger other workflows. (#171, @kelly-sovacool)

## actions 0.6.2

- Fix `changed-files` JSON output handling and improve error messages. (#162, #163, @kelly-sovacool)
- `build-docker` updates:
  - Fix when run on forks: do not attempt to push to dockerhub if necessary secrets are not set. (#164, @kelly-sovacool)
  - New output: `push_success` reports whether the docker image was pushed successfully. (#167, @kelly-sovacool)
  - Only build if the image on dockerhub does not exist or is older than the dockerfile timestamp. (#166, @kelly-sovacool)
- Minor documentation improvements. (#165, @kelly-sovacool)

## actions 0.6.1

- Fix `changed-files`: do not use pip cache with `setup-python` since the repo is not checked out. (#158, @kelly-sovacool)
- Fix forgotten actions that were missed when previously bumping to the latest versions in anticipation of the node.js 20 deprecation. (#159, @kelly-sovacool)

## actions 0.6.0

- New action: `changed-files` to detect files that changed matching a pattern. (#152, @kelly-sovacool)
  - Can compare the most recent commit only or the entire PR changes by setting the `comparison-mode` option. (#156, @kelly-sovacool)
- Bump actions versions to the latest release in anticipation of the node.js 20 deprecation. (#149, @kelly-sovacool)
- Improve build-docker example workflows to prevent excessive docker updates. (#153, @kelly-sovacool)

## actions 0.5.3

- Improve `maintain-milestones`:
  - Only close the immediately prior year's milestones after May of the current year for performance reviews. (#145, @kelly-sovacool)
  - Use a toggle to control dry-run mode. (#146, @kelly-sovacool)

## actions 0.5.2

- New action `sync-copilot-instructions` synchronizes the copilot instructions file across CCBR repos. (#132, @kelly-sovacool, @kopardev)
- New action `maintain-milestones` manages issue milestones across repositories. (#127, @kopardev, @kelly-sovacool)
- Improve documentation for the CLI. (#135, @kelly-sovacool)
- Improve post-release PR title. (#142, @kelly-sovacool)

## actions 0.5.1

- fix `build-docker` to properly use the path to the print versions script and support dockerfiles with entrypoints set. (#126, @kelly-sovacool)

## actions 0.5.0

- fix `build-docker` - refactor the print versions script to use bash so it can run even if python isn't installed. (#111, @kelly-sovacool)
- `post-release` - update sliding tags instead of branches. (#119, @kelly-sovacool)

## actions 0.4.1

- `check-links` - only open an issue if there are broken links. (#105, @kelly-sovacool)
- fix `build-docker` - use everything after the first dot in the dockerfile name as the version tag. (#109, @kelly-sovacool)

## actions 0.4.0

- New action `install-r-pak` to install R package dependencies with optional version pins. (#92, #93, @kelly-sovacool)
- `user-projects`: now supports GitHub App authentication in addition to token-based authentication, providing enhanced security and better integration with organization workflows. (#99, @kelly-sovacool)
- `techdev-project`: uses CCBR-bot GitHub App authentication instead of the custom personal access token. (#101, @kelly-sovacool)
- docs: add GitHub App authentication guidance and examples, plus `user-projects` README. (#101, @kelly-sovacool)

## actions 0.3.0

- New example workflow: `check-links` -- automatically checks all links in the repository and reports broken links. (#80, @kelly-sovacool)
- New function `write_citation()` to write citation.cff files to other formats, e.g. codemeta. (#87,#89, @kelly-sovacool)
  - Now performed in `draft-release` action and in `auto-format` example workflow.

## actions 0.2.7

- `mkdocs-mike`: new option `strict-semver` to toggle whether to enforce strict semantic versioning or allow a relaxed format with only the major and minor components. (#72, @kelly-sovacool)
- refactor: update `get_latest_release_tag/hash` usage for ccbr_tools >= v0.3.0. (#74, @kelly-sovacool)

## actions 0.2.6

- set permissions for all example workflows to satisfy codeQL alerts. (#65, @kelly-sovacool)
- trigger `auto-format` when running `draft-release`. (#68, @kelly-sovacool)

## actions 0.2.5

- fix `post-release` to force-push the sliding branch with the latest tag. (#61, @kelly-sovacool)
- fix broken links to example workflows in docs website. (#62, @kelly-sovacool)
- fix `build-docker` to set `$DOCKERFILE_PATH` separately from `$DOCKERFILE` to prevent variable clasing while building containers. (#63, @kelly-sovacool)

## actions 0.2.4

- fix `post-release` to make sure the sliding branch is created from the latest release tag. (#53, @kelly-sovacool)
- fix `build-docker` to set `$DOCKERFILE_BASENAME` for copying the Dockerfile inside the container. (#59, @kelly-sovacool)
- improvements to documentation website:
  - add contributors page. (#54, @kelly-sovacool)
  - list example workflows and improve navigation. (#55, @kelly-sovacool)
  - use FNL theme from ccbr_tools. (#57, @kelly-sovacool)
- New CLI and command `ccbr_actions use-example` to copy example GitHub Actions workflows to a repository. (#58, @kelly-sovacool)

## actions 0.2.3

### bug fixes

- fix `post-release` action to properly update the sliding branch when new releases have incompatible history (typically due to rebasing). (#46, @kelly-sovacool)
- fix `build-docker` to set the docker build context as the same directory as the Dockerfile. (#51, @kelly-sovacool)

### enhancements

- make citation files optional for `draft-release` and `post-release`. (#44, @kelly-sovacool)
  - these actions will no longer error when a repository lacks a citation file.
- new documentation website: <https://CCBR.github.io/actions>. (#48, #49, @kelly-sovacool)

## actions 0.2.2

- fix `print_versions.py` script to work with new JSON version proposed in [CCBR/Dockers2 issue 150](https://github.com/CCBR/Dockers2/issues/150). (#39, @kopardev)

## actions 0.2.1

- fix bug in `build-docker`, where version information was overwriting the docker container information in the README file & dockerhub description. (#35, @kelly-sovacool)

## actions 0.2.0

- new actions & example workflows:
  - `label-issue-repo-name` - Label issues & PRs with the repository name
  - `add-issue-label-list` - Update issue description with a list of issues of a given label
  - `update-cff-R` - For R packages: update the CITATION.cff file based on the DESCRIPTION file.
  - `build-docker` - Build docker containers for [CCBR/Dockers2](https://github.com/CCBR/dockers2). (#31, #33, @kelly-sovacool)
- minor documentation improvements.

## actions 0.1.3

- fix: make sure `get_latest_release_hash()` and `get_current_hash()` strip newlines in hash strings. (@kelly-sovacool)
  - this bug caused a malformed command string in `is_ancestor()`, which caused `mkdocs-mike` to fail.
- set `update-sliding-branch` to false by default in `post-release` action. (#18, @kelly-sovacool)
- fix bug that prevented `mkdocs-mike` from working on repos with no release. (#20, @kelly-sovacool)
- fix: resolve symlinks when writing files. (#23, #24, @kelly-sovacool)

## actions 0.1.2

- fix the `draft-release` action to properly use the full owner & repo name when creating a draft release. (#13, @kelly-sovacool)
- new option in `post-release` to update a sliding branch (typically named `v<major>.<minor>`) with new patch releases. (#13, #16, @kelly-sovacool)
- fix logic for `get_latest_release_tag()` to ignore draft releases. (#14, @kelly-sovacool)

## actions 0.1.1

- fix `draft-release` action to only use a manual version if it is provided, otherwise default to automatically determine it based on conventional commits. (#10, @kelly-sovacool)
- document one-time setup steps for `mkdocs-mike` action. (#11, @kelly-sovacool)

## actions 0.1.0

This is the first release of `ccbr_actions`! 🎉

### New actions

- `mkdocs-mike`- Deploy documentation to github pages
  using mkdocs + mike. (#1, @kelly-sovacool)
- `draft-release`- Draft a new release based on
  conventional commits and prepare release notes. (#4, @kelly-sovacool)
- `post-release` - Post-release cleanup chores, intended
  to be triggered by publishing a release. (#4, @kelly-sovacool)

### New examples

See [examples/](/examples):

- `build-nextflow.yml`
- `build-python.yml`
- `build-snakemake.yml`
- `docs-mkdocs.yml`
- `docs-quarto.yml`
- `draft-release.yml`
- `post-release.yml`
- `techdev-project.yml`
- `user-projects.yml`

### Package

`ccbr_actions` is a new Python package with helper functions for our custom GitHub Actions. (#1, @kelly-sovacool)
