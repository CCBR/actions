# draft-release

**`draft-release`** - Draft a new release based on conventional commits
and prepare release notes

This action helps create a draft release based on the contents of the
changelog and commit history. It is designed to be used in a manually
triggered workflow to draft a release.

For how this action fits into the overall release process, see the
[release workflow
guide](https://ccbr.github.io/actions/release-workflow.html).

This action checks out the latest commit in the branch you run the
workflow from, updates files (including `CHANGELOG.md`, `VERSION`,
`CITATION.cff`, and `codemeta.json`), then runs the auto-format workflow
to completion and creates a draft release targeting the final formatted
commit. The provided token needs the `actions: write` permission to
dispatch and monitor the formatter. If GitHub has not made the
dispatched run visible yet, the action briefly retries the status check
without dispatching another run. The action checks the formatter’s
status every 15 seconds and fails if it has not finished within 30
minutes. If the repository has no `.github/workflows/auto-format.yml`,
the action skips formatting and targets the pushed release branch.

Existing repositories should update `.github/workflows/auto-format.yml`
from the [current example](../examples/auto-format.yml). Older copies
may fail when dispatched or report success even when formatting or
pushing fails.

Also update `.github/workflows/draft-release.yml` from the [current
example](../examples/draft-release.yml) to serialize preparations across
source branches. All workflows targeting the same draft branch must
share its concurrency group. GitHub replaces an existing pending run
when a newer run is queued.

After the workflow completes, navigate to the Releases page on GitHub
and ensure everything looks correct. Before publishing, confirm that the
release target is the prepared commit on the configured draft branch,
not the original source branch. The action refuses to create a draft if
its version tag already points to another commit in the release
repository. A new draft tag may not exist until the release is
published. The action never moves an existing tag automatically; check
whether it has a published release before correcting a stale tag.

> \[!WARNING\] If your repository contains a `DESCRIPTION` file
> (i.e. it’s an R package), do **not** run this action via
> `jobs.<job_id>.container: nciccbr/ccbr_actions:...`. This action
> relies on `r-lib/actions/setup-r-dependencies` to install both `cffr`
> and your package’s own dependencies declared in `DESCRIPTION`; the
> container only has `cffr` preinstalled, so your package’s dependencies
> would be missing. Run on a normal runner (no `container`) so that step
> can install everything your package needs.

When running in the `nciccbr/ccbr_actions` container, the `ccbr_actions`
package is already installed in the image. Its version is the version
used to build the image, normally indicated by the image tag (for
example, `nciccbr/ccbr_actions:v0.7.2`); `ccbr-actions-version` cannot
override it.

## Usage

Required input files:

- `CHANGELOG.md` - a changelog or news file with entries in reverse
  chronological order. The newest entry should contain a header with the
  phrase “development version”.
- `VERSION` - a single-source version file.

For R packages, the action uses `NEWS.md` (or `NEWS`) instead of
`CHANGELOG.md`, and `DESCRIPTION` instead of `VERSION`.

`CITATION.cff` is optional. If present, it is updated along with the
release; if absent, the release proceeds without citation metadata.
Missing required files produce an actionable error before release
preparation starts.

For a repository’s first release, set `version-tag` manually (for
example `v0.1.0`), because conventional-commit version detection may not
have a previous release to compare against.

When you’re ready to draft a new release, [run the workflow
manually](https://docs.github.com/en/actions/managing-workflow-runs-and-deployments/managing-workflow-runs/manually-running-a-workflow).
After the workflow completes, there will be a new draft release that you
can review and choose to publish.

When `version-tag` is provided, the action uses that version even if
there are no new commits or no conventional commits that determine a
version bump. When `version-tag` is omitted, the commit history must
determine the next version.

The action uses the tag of the release GitHub marks **Latest** as the
baseline for calculating and validating the next version. If GitHub has
no Latest release, the action falls back to the most recent tag as
before. Set `base-tag` to an existing SemVer tag to draft from a
maintenance release or prerelease instead, or if the Latest release does
not have a SemVer tag.

To draft the next prerelease in the same series, set `version-tag` to a
tag that increments the final numeric identifier by one, for example
`v3.0.0-alpha.2` after `v3.0.0-alpha.1`. You can also advance to a
different prerelease according to [SemVer
precedence](https://semver.org/#spec-item-11), such as `v3.0.0-beta.1`,
or promote a prerelease to the final `v3.0.0`. These transitions keep
the same major, minor, and patch numbers. Build metadata does not affect
precedence. Set `base-tag` to the previous prerelease if GitHub still
marks a stable release as Latest.

### Basic example

[draft-release.yml](/examples/draft-release.yml)

```yaml
name: draft-release

on:
  workflow_dispatch:
    inputs:
      version-tag:
        description: |
          Semantic version tag for next release.
          If not provided, it will be determined based on conventional commit history.
          Example: v2.5.11
        required: false
        type: string
        default: ""

permissions:
  contents: write
  pull-requests: write
  actions: write

concurrency:
  group: draft-release-${{ github.repository }}-release-draft
  cancel-in-progress: false

jobs:
  draft-release:
    runs-on: ubuntu-latest
    # optional: run in the ccbr_actions image (built for each release tag) to skip
    # installing python/R/ccbr_actions -- omit `container` to install them via pip instead.
    # do NOT set `container` if this repo is an R package (i.e. has a DESCRIPTION file):
    # setup-r-dependencies installs both cffr and your package's own DESCRIPTION
    # dependencies, but the container only has cffr preinstalled.
    container: nciccbr/ccbr_actions:latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0 # required to include tags
      - uses: CCBR/actions/draft-release@v0.9.3
        with:
          github-token: ${{ github.token }}
          version-tag: ${{ github.event.inputs.version-tag }}
```

### Customized inputs

```yaml
steps:
  - uses: actions/checkout@v7
    with:
      fetch-depth: 0 # required to include tags
  - uses: CCBR/actions/draft-release@main
    with:
      github-token: ${{ github.token }}
      version-tag: ${{ github.event.inputs.version-tag }}
      ccbr-actions-version: main
      python-version: 3.14
      draft-branch: "release-draft"
      version-filepath: VERSION
      changelog-filepath: CHANGELOG.md
      citation-filepath: CITATION.cff
      dev-header: "development version"
      github-actor: "41898282+github-actions[bot]"
```

## Inputs

- `version-tag`: Semantic version tag for next release. If not provided,
  it will be determined based on conventional commit history. Example:
  v2.5.11.
- `base-tag`: Existing SemVer tag to compare against instead of the
  release GitHub marks Latest.
- `github-token`: GitHub Actions token (e.g. github.token) with actions:
  write permission. **Required.**
- `ccbr-actions-version`: The version of ccbr_actions to install when
  running outside the ccbr_actions container. **Required.** Default:
  `latest`.
- `python-version`: The version of Python to install. **Required.**
  Default: `3.14`.
- `draft-branch`: The branch name to push changes to for the release
  draft. **Required.** Default: `release-draft`.
- `version-filepath`: Path to the file containing the current version.
  Default: `VERSION`.
- `description-filepath`: Path to the R DESCRIPTION file, used when an R
  package is detected. Default: `DESCRIPTION`.
- `changelog-filepath`: Path to the changelog or news file. Default:
  `CHANGELOG.md`.
- `citation-filepath`: Path to the citation file. Default:
  `CITATION.cff`.
- `dev-header`: Header string to match to find the development version
  entry in the changelog, typically of the form ‘\## <software name>
  development version’. Default: `development version`.
- `github-actor`: Username of GitHub actor for the git commit when the
  docs branch is deployed. **Required.** Default:
  `41898282+github-actions[bot]`.
- `dry-run`: Print release commands without creating release artifacts.
  Default: `false`.
