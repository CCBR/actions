# set-project-target-date

**`set-project-target-date`** - Set project TargetDate fields when issues close or pull requests merge

Set the `TargetDate` date field in each GitHub Project containing an issue or
pull request to its closure or merge date (UTC). Pull requests closed without
merging are ignored. Projects without a date field named `TargetDate` are
skipped with a warning. Existing values are overwritten.

## Usage

Run on `issues: closed` and `pull_request_target: closed` events:

```yaml
on:
  issues:
    types: [closed]
  pull_request_target:
    types: [closed]

jobs:
  target-date:
    runs-on: ubuntu-latest
    steps:
      - uses: CCBR/actions/set-project-target-date@main
        with:
          github-token: ${{ secrets.PROJECTS_TOKEN }}
```

Supply a GitHub App installation token with read and write access to the
relevant organization or user projects, or a personal access token with
`read:project` and `project` scopes. The default `GITHUB_TOKEN` generally
cannot access Projects. The token must be able to read the issue or pull
request and every project to be updated; inaccessible projects cannot be
discovered. Create the token before this step if using a GitHub App.

`pull_request` closed events are also supported, but tokens may be restricted
for pull requests from forks. With `pull_request_target`, do not check out or
execute untrusted pull request code in the same privileged job.

## Inputs

- `github-token`: Token with read and write access to all relevant GitHub Projects. **Required.**
