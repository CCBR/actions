# post-release

**`post-release`** - Post-release cleanup chores, intended to be
triggered by publishing a release

This action is designed to be triggered by publishing a release. On
completion, it will open a pull request to merge post-release clean up
chores such as bumping the development version in the version file and
changelog. It works best when used in conjunction with
[`draft-release`](/draft-release) to help automate parts of the release
process.

For how the two actions fit together, see the [release workflow
guide](https://ccbr.github.io/actions/release-workflow.html).

Before replacing a cleanup branch or changing files, the action checks
that the published tag matches the version file, the newest release
heading, and any version in `CITATION.cff`. It also rejects a changelog
that still has a development heading. If validation fails, review the
release’s target before retrying; the action does not change the
published tag.

The action also approves workflow runs awaiting approval for the cleanup
PR, limited to the PR’s current head commit. The `github-token` input
must have `actions: write` permission, in addition to the permissions
needed to commit changes and open a pull request.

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

Required files:

- `CHANGELOG.md` - a changelog or news file with entries in reverse
  chronological order. Its newest release heading must match the
  published tag.
- `VERSION` - a single-source version file matching the published tag.
- `CITATION.cff` - a citation file. (optional)

For R packages, `NEWS.md` (or `NEWS`) and `DESCRIPTION` are used
instead. Dry-run mode prints commands without validating release
metadata.

### Basic example

[post-release.yml](/examples/post-release.yml)

```yaml
name: post-release

on:
  release:
    types:
      - published

permissions:
  contents: write
  pull-requests: write
  actions: write

jobs:
  cleanup:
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
          fetch-depth: 0
      - uses: CCBR/actions/post-release@v0.9.3
        with:
          github-token: ${{ github.token }}
          update-sliding-tags: false
```

### Customized inputs

```yaml
steps:
  - uses: actions/checkout@v4
    with:
      fetch-depth: 0
  - uses: CCBR/actions/post-release@main
    with:
      github-token: ${{ github.token }}
      ccbr-actions-version: main
      python-version: 3.11
      pr-branch: release/${{ github.ref_name }}
      draft-branch: release-draft
      version-filepath: VERSION
      changelog-filepath: CHANGELOG.md
      citation-filepath: CITATION.cff
      dev-header: "development version"
      github-actor: "41898282+github-actions[bot]"
      update-sliding-tags: false
```

## Inputs

- `github-token`: GitHub token with contents:write, pull-requests:write,
  and actions:write permissions (e.g. github.token). **Required.**
- `ccbr-actions-version`: The version of CCBR/actions to install when
  running outside the ccbr_actions container. **Required.** Default:
  `latest`.
- `python-version`: The version of Python to install. **Required.**
  Default: `3.14`.
- `pr-branch`: Branch to use for the post-release chores, from where a
  PR will be opened. Recommended to use ‘release/{TAG_NAME}’.
  **Required.** Default: `release/${{ github.ref_name }}`.
- `draft-branch`: Branch used for the prior release draft (see
  `draft-release` action). **Required.** Default: `release-draft`.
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
- `update-sliding-tags`: Whether to update the sliding tags (major.minor
  & latest) to the new patch version. Default: `false`.
- `dry-run`: Print cleanup commands without creating branches, commits,
  or pull requests. Default: `false`.
