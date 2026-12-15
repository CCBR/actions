import json
import os
import subprocess
import sys
import warnings
from pathlib import Path

import pytest
import yaml
from ccbr_tools.shell import exec_in_context, shell_run

from ccbr_actions.data import get_file_path
from ccbr_actions.release import (
    _get_remote_branch_hash,
    create_release_draft,
    get_changelog_lines,
    get_news_filepath,
    get_r_dev_version,
    get_release_version,
    is_r_package,
    is_strict_semver,
    post_release_cleanup,
    prepare_draft_release,
    push_release_draft_branch,
    regenerate_citation_from_description,
    set_release_version,
    validate_post_release_files,
    write_description_version,
    write_lines,
)

POST_RELEASE_PR_CREATE_COMMAND = (
    "gh pr create --title 'chore: post-release cleanup for ${{ github.ref_name }}' "
    "--body 'Automated post-release cleanup.' --base main --head ${{ inputs.branch }} "
    "--reviewer ${{ github.triggering_actor }}"
)


def test_write_lines(tmp_path):
    tmp_file = tmp_path / "tmp.txt"
    write_lines(tmp_file, ["hello\n", "world"], debug=False)
    assert tmp_file.read_text() == "hello\nworld"


def test_prepare_draft_release(tmp_path, github_output_file, data_dir):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    original_cwd = os.getcwd()
    os.chdir(repo_dir)
    # Initialize a git repository to avoid git rev-parse errors
    shell_run("git init > /dev/null 2>&1")
    shell_run(
        "git -c user.name=ci -c user.email=ci@example.com commit --allow-empty -m 'initial commit' > /dev/null 2>&1"
    )
    try:
        output = exec_in_context(
            prepare_draft_release,
            next_version_manual="v1.0.0",
            next_version_convco="v1.0.0",
            current_version="v0.9.10",
            gh_event_name="push",
            changelog_filepath=str(data_dir / "example_changelog.md"),
            dev_header="development version",
            release_notes_filepath=str(data_dir / "latest-release.md"),
            version_filepath=str(data_dir / "VERSION"),
            citation_filepath=str(data_dir / "CITATION.cff"),
            release_branch="release-draft",
            pr_ref_name="PR_BRANCH_NAME",
            repo="CCBR/actions",
            debug=True,
        )
    finally:
        os.chdir(original_cwd)
    assert "gh release create v1.0.0 --draft --notes-file " in output
    assert (
        "latest-release.md --title 'actions 1.0.0' --repo CCBR/actions --target "
        in output
    )


def test_prepare_draft_release_missing_required_file(github_output_file, data_dir_rel):
    with pytest.raises(FileNotFoundError) as exc_info:
        prepare_draft_release(
            next_version_manual="v1.0.0",
            next_version_convco="v1.0.0",
            current_version="v0.9.10",
            gh_event_name="push",
            changelog_filepath=str(data_dir_rel / "example_changelog.md"),
            dev_header="development version",
            release_notes_filepath=str(data_dir_rel / "latest-release.md"),
            version_filepath=str(data_dir_rel / "missing-VERSION"),
            citation_filepath="not/a/file.cff",
            release_branch="release-draft",
            pr_ref_name="PR_BRANCH_NAME",
            repo="CCBR/actions",
            debug=True,
        )
    assert "Missing required release file(s)" in str(exc_info.value)
    assert "version" in str(exc_info.value)


def test_prepare_draft_release_missing_changelog(github_output_file, data_dir_rel):
    with pytest.raises(FileNotFoundError) as exc_info:
        prepare_draft_release(
            next_version_manual="v1.0.0",
            next_version_convco="v1.0.0",
            current_version="v0.9.10",
            gh_event_name="push",
            changelog_filepath=str(data_dir_rel / "missing-CHANGELOG.md"),
            release_notes_filepath=str(data_dir_rel / "latest-release.md"),
            version_filepath=str(data_dir_rel / "VERSION"),
            citation_filepath="not/a/file.cff",
            debug=True,
        )

    assert "Missing required release file(s)" in str(exc_info.value)
    assert "changelog" in str(exc_info.value)


def test_prepare_draft_release_without_optional_citation(github_output_file, tmp_path):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "CHANGELOG.md").write_text("## actions development version\n\nnotes\n")
    (repo_dir / "VERSION").write_text("0.9.10\n")
    (repo_dir / "latest-release.md").write_text("")
    original_cwd = os.getcwd()
    os.chdir(repo_dir)
    shell_run("git init > /dev/null 2>&1")
    shell_run(
        "git -c user.name=ci -c user.email=ci@example.com commit --allow-empty -m 'initial commit' > /dev/null 2>&1"
    )
    try:
        output = exec_in_context(
            prepare_draft_release,
            next_version_manual="v1.0.0",
            next_version_convco="v1.0.0",
            current_version="v0.9.10",
            gh_event_name="push",
            changelog_filepath="CHANGELOG.md",
            release_notes_filepath="latest-release.md",
            version_filepath="VERSION",
            citation_filepath="CITATION.cff",
            repo="CCBR/actions",
            debug=True,
        )
    finally:
        os.chdir(original_cwd)

    assert "gh release create v1.0.0" in output
    assert "CITATION.cff" not in output


def test_create_release_draft(data_dir_rel):
    assert exec_in_context(
        create_release_draft,
        release_branch="release-draft",
        next_version="v1",
        release_notes_filepath=str(data_dir_rel / "example_changelog.md"),
        release_target="HEAD",
        repo="CCBR/actions",
        debug=True,
    ).startswith(
        f"gh release create v1 --draft --notes-file {data_dir_rel / 'example_changelog.md'} --title 'actions 1' --repo CCBR/actions --target HEAD\n"
    )


@pytest.mark.parametrize("existing_hash", [None, "abc123"])
def test_create_release_draft_allows_missing_or_matching_tag(
    monkeypatch, existing_hash
):
    expected_hash = "abc123"
    tag_ref = "refs/tags/v1.2.3"
    calls = []

    def fake_shell_run(command, **kwargs):
        calls.append(command)
        if command.startswith("gh api "):
            assert kwargs == {"concat_output": False}
            if existing_hash is None:
                return "[]", ""
            return json.dumps(
                [{"ref": tag_ref, "object": {"type": "commit", "sha": existing_hash}}]
            ), ""
        return "https://github.com/CCBR/actions/releases/tag/v1.2.3"

    monkeypatch.setattr("ccbr_actions.release.shell_run", fake_shell_run)
    result = create_release_draft(
        next_version="v1.2.3",
        release_target=expected_hash,
        repo="CCBR/actions",
    )

    assert result == "https://github.com/CCBR/actions/releases/tag/v1.2.3"
    assert len(calls) == 2
    assert calls[0] == "gh api repos/CCBR/actions/git/matching-refs/tags/v1.2.3"
    assert calls[1].startswith("gh release create v1.2.3")


def test_create_release_draft_rejects_stale_tag(monkeypatch):
    calls = []

    def fake_shell_run(command, **kwargs):
        calls.append(command)
        assert kwargs == {"concat_output": False}
        return json.dumps(
            [
                {
                    "ref": "refs/tags/v1.2.3",
                    "object": {"type": "commit", "sha": "deadbeef"},
                }
            ]
        ), ""

    monkeypatch.setattr("ccbr_actions.release.shell_run", fake_shell_run)
    with pytest.raises(ValueError, match="already points to deadbeef"):
        create_release_draft(
            next_version="v1.2.3",
            release_target="abc123",
            repo="upstream/project",
        )

    assert calls == ["gh api repos/upstream/project/git/matching-refs/tags/v1.2.3"]


@pytest.mark.parametrize("commit_hash", ["abc123", "deadbeef"])
def test_create_release_draft_peels_annotated_tags(monkeypatch, commit_hash):
    calls = []
    api_results = {
        "gh api repos/upstream/project/git/matching-refs/tags/v1.2.3": [
            {"ref": "refs/tags/v1.2.3", "object": {"type": "tag", "sha": "outer"}}
        ],
        "gh api repos/upstream/project/git/tags/outer": {
            "object": {"type": "tag", "sha": "inner"}
        },
        "gh api repos/upstream/project/git/tags/inner": {
            "object": {"type": "commit", "sha": commit_hash}
        },
    }

    def fake_shell_run(command, **kwargs):
        calls.append(command)
        if command in api_results:
            assert kwargs == {"concat_output": False}
            return json.dumps(api_results[command]), ""
        return "https://example.com/release"

    monkeypatch.setattr("ccbr_actions.release.shell_run", fake_shell_run)
    if commit_hash == "deadbeef":
        with pytest.raises(ValueError, match="already points to deadbeef"):
            create_release_draft(
                next_version="v1.2.3", release_target="abc123", repo="upstream/project"
            )
        assert len(calls) == 3
    else:
        assert (
            create_release_draft(
                next_version="v1.2.3", release_target="abc123", repo="upstream/project"
            )
            == "https://example.com/release"
        )
        assert len(calls) == 4
    assert calls[:3] == list(api_results)


def test_create_release_draft_ignores_tag_prefix_matches(monkeypatch):
    def fake_shell_run(command, **kwargs):
        if command.startswith("gh api "):
            return json.dumps(
                [
                    {
                        "ref": "refs/tags/v1.2.3-rc1",
                        "object": {"type": "commit", "sha": "deadbeef"},
                    }
                ]
            ), ""
        return "https://example.com/release"

    monkeypatch.setattr("ccbr_actions.release.shell_run", fake_shell_run)
    assert (
        create_release_draft(
            next_version="v1.2.3", release_target="abc123", repo="upstream/project"
        )
        == "https://example.com/release"
    )


def test_create_release_draft_propagates_tag_lookup_failure(monkeypatch):
    def fake_shell_run(command, **kwargs):
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr("ccbr_actions.release.shell_run", fake_shell_run)
    with pytest.raises(subprocess.CalledProcessError):
        create_release_draft(
            next_version="v1.2.3", release_target="abc123", repo="upstream/project"
        )


def test_create_release_draft_rejects_non_commit_tag(monkeypatch):
    monkeypatch.setattr(
        "ccbr_actions.release.shell_run",
        lambda *_args, **_kwargs: (
            json.dumps(
                [
                    {
                        "ref": "refs/tags/v1.2.3",
                        "object": {"type": "tree", "sha": "deadbeef"},
                    }
                ]
            ),
            "",
        ),
    )
    with pytest.raises(ValueError, match="does not resolve to a commit"):
        create_release_draft(
            next_version="v1.2.3", release_target="abc123", repo="upstream/project"
        )


@pytest.mark.parametrize("tag_object", [None, {}])
def test_create_release_draft_rejects_malformed_tag(monkeypatch, tag_object):
    monkeypatch.setattr(
        "ccbr_actions.release.shell_run",
        lambda *_args, **_kwargs: (
            json.dumps([{"ref": "refs/tags/v1.2.3", "object": tag_object}]),
            "",
        ),
    )
    with pytest.raises((TypeError, KeyError)):
        create_release_draft(
            next_version="v1.2.3", release_target="abc123", repo="upstream/project"
        )


def test_push_release_draft_branch(data_dir_rel):
    assert exec_in_context(
        push_release_draft_branch,
        release_branch="release-draft",
        pr_ref_name="v1",
        next_version="v1",
        files=[str(data_dir_rel / "example_changelog.md")],
        debug=True,
    ).startswith(
        f"""git push origin --delete release-draft || echo "No release-draft branch to delete"
git switch -c release-draft || git switch release-draft
git merge --ff-only v1

git add {data_dir_rel / "example_changelog.md"}
git commit -m 'chore: 🤖 prepare release v1'
git push --set-upstream origin release-draft

"""
    )


def test_get_changelog_lines(data_dir_rel):
    new_changelog, release_notes = get_changelog_lines(
        "0.1.0",
        "0.2.0",
        changelog_filepath=str(data_dir_rel / "example_changelog.md"),
    )
    assert new_changelog[0] == "## actions 0.2.0\n"
    assert release_notes == ["\n", "development version notes go here\n", "\n"]


def test_get_changelog_lines_first_release(data_dir_rel):
    new_changelog, release_notes = get_changelog_lines(
        "",
        "0.2.0",
        changelog_filepath=str(data_dir_rel / "example_changelog.md"),
    )
    assert new_changelog[0] == "## actions 0.2.0\n"
    assert release_notes[:3] == ["\n", "development version notes go here\n", "\n"]
    assert "## actions 0.1.0\n" in release_notes


def test_get_changelog_lines_first_release_includes_history(data_dir_rel):
    _changelog_lines, release_notes = get_changelog_lines(
        "",
        "0.2.0",
        changelog_filepath=str(data_dir_rel / "example_changelog.md"),
    )

    assert "## actions 0.1.0\n" in release_notes
    assert "This is the first release of `ccbr_actions`! 🎉\n" in release_notes


def test_get_changelog_lines_case_insensitive_dev_header(data_dir_rel):
    new_changelog, release_notes = get_changelog_lines(
        "",
        "0.2.0",
        changelog_filepath=str(data_dir_rel / "example_changelog_capitalized.md"),
    )
    assert new_changelog[0] == "## 0.2.0\n"
    assert release_notes[:3] == ["\n", "development version notes go here\n", "\n"]


def test_get_changelog_lines_sinclair(data_dir_rel):
    new_changelog, release_notes = get_changelog_lines(
        "0.3.0",
        "0.3.1",
        changelog_filepath=str(data_dir_rel / "sinclair_changelog.md"),
    )
    assert isinstance(new_changelog, list)
    assert isinstance(release_notes, list)


def test_get_changelog_lines_error(data_dir_rel):
    with pytest.raises(ValueError) as exc_info1:
        get_changelog_lines(
            "0.1..9000",
            "0.2.0",
            changelog_filepath=str(data_dir_rel / "example_changelog.md"),
        )
    with pytest.raises(ValueError) as exc_info2:
        get_changelog_lines(
            "0.1.0",
            "alpha-0.2.0",
            changelog_filepath=str(data_dir_rel / "example_changelog.md"),
        )
    with pytest.raises(ValueError) as exc_info3:
        get_changelog_lines(
            "0.1.0",
            "",
            changelog_filepath=str(data_dir_rel / "example_changelog.md"),
        )
    assert "Version 0.1..9000 does not match semantic versioning pattern" in str(
        exc_info1.value
    )
    assert "Version alpha-0.2.0 does not match semantic versioning pattern" in str(
        exc_info2.value
    )
    assert "next_version_strict must not be blank" in str(exc_info3.value)


def test_get_release_version():
    assert (
        get_release_version(
            next_version_manual="",
            next_version_convco="v1.10.0",
            current_version="v1.9.10",
        )
        == "v1.10.0"
    )
    assert (
        get_release_version(
            next_version_manual="v0.1.0",
            next_version_convco="",
            current_version="",
        )
        == "v0.1.0"
    )
    assert (
        get_release_version(
            next_version_manual="v1.10.0",
            next_version_convco="",
            current_version="v1.9.10",
        )
        == "v1.10.0"
    )
    assert (
        get_release_version(
            next_version_manual="",
            next_version_convco="v0.1.0",
            current_version="",
        )
        == "v0.1.0"
    )
    assert (
        get_release_version(
            next_version_manual="v1.10.0",
            next_version_convco="v1.9.11",
            current_version="v1.9.10",
        )
        == "v1.10.0"
    )


@pytest.mark.parametrize(
    ("current_version", "next_version", "with_leading_v"),
    [
        ("v3.0.0-alpha.1", "v3.0.0-alpha.2", True),
        ("v3.0.0-rc.test.9", "v3.0.0-rc.test.10", True),
        ("3.0.0-1", "3.0.0-2", False),
        ("v3.0.0-alpha.1+build.9", "v3.0.0-alpha.2+build.1", True),
    ],
)
def test_get_release_version_accepts_prerelease_increment(
    current_version, next_version, with_leading_v
):
    assert (
        get_release_version(
            next_version_manual=next_version,
            current_version=current_version,
            with_leading_v=with_leading_v,
        )
        == next_version
    )


@pytest.mark.parametrize(
    "next_version",
    [
        "v3.0.0-alpha.1",
        "v3.0.0-alpha.1+build.2",
        "v3.0.0-alpha.0",
        "v3.0.0-alpha.3",
        "v3.0.2-alpha.2",
    ],
)
def test_get_release_version_rejects_invalid_prerelease_increment(next_version):
    with pytest.raises(ValueError, match="Next version must only increment"):
        get_release_version(
            next_version_manual=next_version,
            current_version="v3.0.0-alpha.1",
        )


@pytest.mark.parametrize(
    ("current_version", "next_version", "with_leading_v"),
    [
        ("v3.0.0-alpha.2", "v3.0.0-beta.1", True),
        ("v3.0.0-beta.1", "v3.0.0-rc.1", True),
        ("v3.0.0-rc.1", "v3.0.0", True),
        ("3.0.0-alpha", "3.0.0-alpha.1", False),
        ("v3.0.0-1", "v3.0.0-alpha", True),
        ("v3.0.0-alpha.9", "v3.0.0-alpha.beta", True),
        ("v3.0.0-alpha.9.x", "v3.0.0-alpha.10.x", True),
        ("v3.0.0-rc.1+build.2", "v3.0.0+build.1", True),
    ],
)
def test_get_release_version_accepts_prerelease_promotion(
    current_version, next_version, with_leading_v
):
    assert (
        get_release_version(
            next_version_manual=next_version,
            current_version=current_version,
            with_leading_v=with_leading_v,
        )
        == next_version
    )


@pytest.mark.parametrize(
    ("current_version", "next_version"),
    [
        ("v3.0.0-beta.1", "v3.0.0-alpha.2"),
        ("v3.0.0-alpha.beta", "v3.0.0-alpha.9"),
        ("v3.0.0-alpha.10.x", "v3.0.0-alpha.9.x"),
        ("v3.0.0-alpha.1", "v3.0.0-alpha"),
        ("v3.0.0-beta", "v3.0.0-BETA"),
        ("v3.0.0-rc.1+build.1", "v3.0.0-rc.1+build.2"),
        ("v3.0.0", "v3.0.0-rc.1"),
        ("v3.0.0-alpha.1", "v3.0.2-beta.1"),
    ],
)
def test_get_release_version_rejects_invalid_prerelease_promotion(
    current_version, next_version
):
    with pytest.raises(ValueError, match="Next version must only increment"):
        get_release_version(
            next_version_manual=next_version,
            current_version=current_version,
        )


def test_get_release_version_first_release_missing_manual():
    with pytest.raises(ValueError) as exc_info:
        get_release_version(
            next_version_manual="",
            next_version_convco="",
            current_version="",
        )
    assert "Unable to determine next release version" in str(exc_info.value)


def test_get_release_version_warning():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with pytest.raises(UserWarning) as exc_info1:
            get_release_version(
                next_version_manual="v2.0.0",
                next_version_convco="v1.10.0",
                current_version="v1.9.10",
            )
    with pytest.raises(ValueError) as exc_info2:
        get_release_version(
            next_version_manual="v3.0.0",
            next_version_convco="v1.10.0",
            current_version="v1.9.10",
        )
    assert (
        "Manual version (v2.0.0) not equal to version determined by conventional commit history (v1.10.0)"
        in str(exc_info1.value)
    )
    assert (
        "Next version must only increment one number at a time. Current version: v1.9.10. Proposed next version: v3.0.0."
        in str(exc_info2.value)
    )


def test_get_release_version_semver_error():
    with pytest.raises(ValueError) as exc_info:
        get_release_version(next_version_manual="v2", current_version="v1")
    assert "Tag v2 does not match semantic versioning guidelines." in str(
        exc_info.value
    )
    with pytest.raises(ValueError) as exc_info:
        get_release_version(next_version_manual="v1.2.3.9000", current_version="v1.2.2")
    assert "Tag v1.2.3.9000 does not match semantic versioning guidelines." in str(
        exc_info.value
    )


def test_get_r_dev_version():
    assert get_r_dev_version("0.2.0") == "0.2.0.9000"
    assert get_r_dev_version("v0.2.0") == "0.2.0.9000"


@pytest.mark.parametrize(
    "version",
    ["", " 1.2.3 ", "0.2.0.9000", "1.0", "v1.0", "1.2.a", "1.2.3-alpha", "1.2.3.4"],
)
def test_get_r_dev_version_error(version):
    with pytest.raises(ValueError) as exc_info:
        get_r_dev_version(version)
    assert "R package release version must follow semantic versioning" in str(
        exc_info.value
    )


@pytest.mark.parametrize(
    ("version", "with_leading_v", "expected"),
    [
        ("1.2.3", False, True),
        ("v1.2.3", True, True),
        ("1.2.3.9000", False, False),
        ("v1.2.3.9000", True, False),
        ("v1.2", True, False),
        ("1.2", False, False),
    ],
)
def test_is_strict_semver(version, with_leading_v, expected):
    assert is_strict_semver(version, with_leading_v=with_leading_v) is expected


def test_is_r_package(tmp_path):
    desc = tmp_path / "DESCRIPTION"
    desc.write_text("Package: mypkg\nVersion: 0.1.0\n")
    assert is_r_package(description_filepath=desc)


def test_get_news_filepath_default(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert get_news_filepath() == "NEWS.md"


def test_get_news_filepath_prefers_news_md(tmp_path, monkeypatch):
    (tmp_path / "NEWS").write_text("plain")
    (tmp_path / "NEWS.md").write_text("markdown")
    monkeypatch.chdir(tmp_path)
    assert get_news_filepath() == "NEWS.md"


def test_get_news_filepath_falls_back_to_news(tmp_path, monkeypatch):
    (tmp_path / "NEWS").write_text("plain")
    monkeypatch.chdir(tmp_path)
    assert get_news_filepath() == "NEWS"


def test_write_description_version_missing_version_field(tmp_path):
    description = tmp_path / "DESCRIPTION"
    description.write_text("Package: mypkg\nTitle: Example\n")
    with pytest.raises(ValueError) as exc_info:
        write_description_version(description_filepath=description, version="1.2.3")
    assert "No Version field found in DESCRIPTION file" in str(exc_info.value)


def test_write_description_version_updates_field(tmp_path):
    description = tmp_path / "DESCRIPTION"
    description.write_text("Package: mypkg\nVersion: 0.1.0\nTitle: Example\n")
    write_description_version(description_filepath=description, version="1.2.3")
    assert "Version: 1.2.3\n" in description.read_text()


def test_regenerate_citation_from_description_uses_description_dir(tmp_path):
    script_path = get_file_path("regenerate_citation_from_description.R")
    output = exec_in_context(
        regenerate_citation_from_description,
        citation_filepath=str(tmp_path / "pkg" / "CITATION.cff"),
        description_filepath=str(tmp_path / "pkg" / "DESCRIPTION"),
        debug=True,
    )
    assert "DESCRIPTION_FILE=" in output
    assert "CITATION_FILE=" in output
    assert str(tmp_path / "pkg" / "DESCRIPTION") in output
    assert f"Rscript {script_path}" in output


def test_prepare_draft_release_r_package(github_output_file, tmp_path, data_dir):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    original_cwd = os.getcwd()
    os.chdir(repo_dir)
    shell_run("git init > /dev/null 2>&1")
    shell_run(
        "git -c user.name=ci -c user.email=ci@example.com commit --allow-empty -m 'initial commit' > /dev/null 2>&1"
    )
    (repo_dir / "NEWS.md").write_text(
        "## mypkg development version\n\nnotes\n\n## mypkg 0.1.0\n\nolder notes\n"
    )
    description_filepath = repo_dir / "pkg" / "DESCRIPTION"
    description_filepath.parent.mkdir()
    description_filepath.write_text("Package: mypkg\nVersion: 0.1.0\nTitle: Example\n")
    (repo_dir / "CITATION.cff").write_text((data_dir / "CITATION.cff").read_text())
    try:
        output = exec_in_context(
            prepare_draft_release,
            next_version_manual="v0.2.0",
            next_version_convco="v0.2.0",
            current_version="v0.1.0",
            gh_event_name="push",
            changelog_filepath="CHANGELOG.md",
            release_notes_filepath=".github/latest-release.md",
            version_filepath="VERSION",
            citation_filepath="CITATION.cff",
            description_filepath=str(description_filepath),
            repo="CCBR/mypkg",
            debug=True,
        )
    finally:
        os.chdir(original_cwd)
    assert "git add" in output
    assert "NEWS.md" in output
    assert "DESCRIPTION" in output
    assert "Version: 0.2.0" in output
    assert "regenerate_citation_from_description.R" in output
    assert str(description_filepath) in output


def test_prepare_draft_release_r_package_missing_news(
    github_output_file, tmp_path, data_dir
):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    description_filepath = repo_dir / "DESCRIPTION"
    description_filepath.write_text("Package: mypkg\nVersion: 0.1.0\nTitle: Example\n")
    (repo_dir / "CITATION.cff").write_text((data_dir / "CITATION.cff").read_text())
    # NEWS.md intentionally absent
    original_cwd = os.getcwd()
    os.chdir(repo_dir)
    try:
        with pytest.raises(FileNotFoundError) as exc_info:
            prepare_draft_release(
                next_version_manual="v0.2.0",
                current_version="v0.1.0",
                gh_event_name="push",
                changelog_filepath="CHANGELOG.md",
                citation_filepath="CITATION.cff",
                description_filepath=str(description_filepath),
                debug=True,
            )
    finally:
        os.chdir(original_cwd)
    assert "Missing required release file(s)" in str(exc_info.value)
    assert "changelog" in str(exc_info.value)
    assert "NEWS" in str(exc_info.value)


def test_prepare_draft_release_r_package_first_release(
    github_output_file, tmp_path, data_dir
):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    original_cwd = os.getcwd()
    os.chdir(repo_dir)
    shell_run("git init > /dev/null 2>&1")
    shell_run(
        "git -c user.name=ci -c user.email=ci@example.com commit --allow-empty -m 'initial commit' > /dev/null 2>&1"
    )
    (repo_dir / "NEWS.md").write_text("## mypkg development version\n\nnotes\n")
    description_filepath = repo_dir / "DESCRIPTION"
    description_filepath.write_text("Package: mypkg\nVersion: 0.1.0\nTitle: Example\n")
    (repo_dir / "CITATION.cff").write_text((data_dir / "CITATION.cff").read_text())
    try:
        output = exec_in_context(
            prepare_draft_release,
            next_version_manual="v0.1.0",
            next_version_convco="",
            current_version="",  # first release
            gh_event_name="push",
            changelog_filepath="CHANGELOG.md",
            release_notes_filepath=".github/latest-release.md",
            version_filepath="VERSION",
            citation_filepath="CITATION.cff",
            description_filepath=str(description_filepath),
            repo="CCBR/mypkg",
            debug=True,
        )
    finally:
        os.chdir(original_cwd)
    assert "NEWS.md" in output
    assert "DESCRIPTION" in output
    assert "Version: 0.1.0" in output


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        ("dispatch", "boom"),
        ("missing_branch", "missing from the remote"),
    ],
)
def test_prepare_draft_release_fails_if_autoformat_not_ready(
    github_output_file, tmp_path, monkeypatch, data_dir, failure, message
):
    changelog_file = tmp_path / "CHANGELOG.md"
    version_file = tmp_path / "VERSION"
    citation_file = tmp_path / "CITATION.cff"
    notes_file = tmp_path / "latest-release.md"
    changelog_file.write_text(
        "## actions development version\n\nnotes\n\n## actions 0.1.0\n"
    )
    version_file.write_text("0.1.0\n")
    citation_file.write_text((data_dir / "CITATION.cff").read_text())
    _write_auto_format_workflow(tmp_path)
    monkeypatch.chdir(tmp_path)

    monkeypatch.setattr("ccbr_actions.release.precommit_run", lambda *_: None)
    monkeypatch.setattr(
        "ccbr_actions.release.push_release_draft_branch", lambda **_: None
    )
    create_release_calls = []
    monkeypatch.setattr(
        "ccbr_actions.release.create_release_draft",
        lambda **kwargs: create_release_calls.append(kwargs),
    )
    monkeypatch.setattr("ccbr_actions.release.set_output", lambda *_: None)

    if failure == "dispatch":

        def _trigger_workflow_raises(**_):
            raise RuntimeError("boom")

        monkeypatch.setattr(
            "ccbr_actions.release.trigger_workflow", _trigger_workflow_raises
        )
    else:
        monkeypatch.setattr("ccbr_actions.release.trigger_workflow", lambda **_: None)
        monkeypatch.setattr(
            "ccbr_actions.release._get_remote_branch_hash", lambda _: None
        )

    with pytest.raises(RuntimeError, match=message):
        prepare_draft_release(
            next_version_manual="v0.2.0",
            next_version_convco="v0.2.0",
            current_version="v0.1.0",
            gh_event_name="push",
            changelog_filepath=str(changelog_file),
            release_notes_filepath=str(notes_file),
            version_filepath=str(version_file),
            citation_filepath=str(citation_file),
            release_branch="release-draft",
            pr_ref_name="feature/branch",
            repo="CCBR/actions",
            debug=False,
        )

    assert create_release_calls == []


def _write_auto_format_workflow(repo_dir):
    workflow = repo_dir / ".github" / "workflows" / "auto-format.yml"
    workflow.parent.mkdir(parents=True)
    workflow.write_text("name: auto-format\n")


@pytest.mark.parametrize("has_auto_format", [True, False])
def test_prepare_draft_release_targets_formatted_branch(
    github_output_file, tmp_path, monkeypatch, data_dir, has_auto_format
):
    changelog_file = tmp_path / "CHANGELOG.md"
    version_file = tmp_path / "VERSION"
    citation_file = tmp_path / "CITATION.cff"
    notes_file = tmp_path / "latest-release.md"
    changelog_file.write_text(
        "## actions development version\n\nnotes\n\n## actions 0.1.0\n"
    )
    version_file.write_text("0.1.0\n")
    citation_file.write_text((data_dir / "CITATION.cff").read_text())
    if has_auto_format:
        _write_auto_format_workflow(tmp_path)
    monkeypatch.chdir(tmp_path)

    monkeypatch.setattr("ccbr_actions.release.precommit_run", lambda *_: None)
    monkeypatch.setattr(
        "ccbr_actions.release.push_release_draft_branch", lambda **_: None
    )
    trigger_calls = []
    monkeypatch.setattr(
        "ccbr_actions.release.trigger_workflow",
        lambda **kwargs: trigger_calls.append(kwargs),
    )
    monkeypatch.setattr(
        "ccbr_actions.release._get_remote_branch_hash", lambda _: "formatted123"
    )
    create_release_calls = []
    monkeypatch.setattr(
        "ccbr_actions.release.create_release_draft",
        lambda **kwargs: (
            create_release_calls.append(kwargs) or "https://example.com/release"
        ),
    )
    monkeypatch.setattr("ccbr_actions.release.set_output", lambda *_: None)

    release_url = prepare_draft_release(
        next_version_manual="v0.2.0",
        next_version_convco="v0.2.0",
        current_version="v0.1.0",
        gh_event_name="push",
        changelog_filepath=str(changelog_file),
        release_notes_filepath=str(notes_file),
        version_filepath=str(version_file),
        citation_filepath=str(citation_file),
        release_branch="release-draft",
        pr_ref_name="feature/branch",
        repo="CCBR/actions",
        debug=False,
    )

    assert release_url == "https://example.com/release"
    if has_auto_format:
        assert len(trigger_calls) == 1
        assert trigger_calls[0]["wait_for_completion"] is True
    else:
        assert trigger_calls == []
    assert create_release_calls[0]["release_target"] == "formatted123"


@pytest.mark.parametrize(
    ("remote_output", "expected_hash"),
    [
        ("abc123\trefs/heads/release-draft\n", "abc123"),
        ("", None),
    ],
)
def test_get_remote_branch_hash(monkeypatch, remote_output, expected_hash):
    monkeypatch.setattr("ccbr_actions.release.shell_run", lambda _: remote_output)

    assert _get_remote_branch_hash("release-draft") == expected_hash


def test_post_release_cleanup(github_output_file, data_dir_rel):
    output = exec_in_context(
        post_release_cleanup,
        changelog_filepath=str(data_dir_rel / "example_changelog.md"),
        version_filepath=str(data_dir_rel / "VERSION"),
        citation_filepath=str(data_dir_rel / "CITATION.cff"),
        debug=True,
    )
    assert str(data_dir_rel / "CITATION.cff") in output
    assert str(data_dir_rel / "example_changelog.md") in output
    assert str(data_dir_rel / "VERSION") in output
    assert POST_RELEASE_PR_CREATE_COMMAND in output
    assert "git push origin --delete release-draft || echo" in output


def test_post_release_cleanup_r_package(github_output_file, tmp_path, monkeypatch):
    news_file = tmp_path / "NEWS.md"
    description_file = tmp_path / "DESCRIPTION"
    citation_file = tmp_path / "CITATION.cff"
    news_file.write_text("## mypkg 0.2.0\n\nnotes\n")
    description_file.write_text("Package: mypkg\nVersion: 0.2.0\nTitle: Example\n")
    citation_file.write_text("cff-version: 1.2.0\ntitle: test\n")

    monkeypatch.setattr("ccbr_actions.release.precommit_run", lambda *args: None)

    commands = []

    def _shell_run(command):
        commands.append(command)
        return "https://example.com/pr" if "gh pr create" in command else ""

    monkeypatch.setattr("ccbr_actions.release.shell_run", _shell_run)
    monkeypatch.setattr("ccbr_actions.release.set_output", lambda *_: None)

    original_cwd = os.getcwd()
    os.chdir(tmp_path)
    try:
        post_release_cleanup(
            changelog_filepath="CHANGELOG.md",
            version_filepath="VERSION",
            citation_filepath=str(citation_file),
            description_filepath=str(description_file),
            repo="CCBR/mypkg",
            release_tag="v0.2.0",
            pr_branch="release/v0.2.0",
            pr_reviewer="reviewer",
            draft_branch="release-draft",
            debug=False,
        )
    finally:
        os.chdir(original_cwd)

    version_line = next(
        (
            line
            for line in description_file.read_text().splitlines()
            if line.startswith("Version:")
        ),
        None,
    )
    assert version_line is not None, f"No Version line found in {description_file}"
    assert version_line == "Version: 0.2.0.9000"
    assert any(
        "regenerate_citation_from_description.R" in command for command in commands
    )
    assert any(
        f"DESCRIPTION_FILE={description_file}" in command for command in commands
    )


def test_post_release_cleanup_r_package_no_version_field(
    github_output_file, tmp_path, monkeypatch
):
    news_file = tmp_path / "NEWS.md"
    r_package_description = tmp_path / "DESCRIPTION"
    version_source_missing_version_field = tmp_path / "DESCRIPTION.bad"
    news_file.write_text("## mypkg 0.2.0\n\nnotes\n")
    r_package_description.write_text("Package: mypkg\nVersion: 0.2.0\nTitle: Example\n")
    version_source_missing_version_field.write_text("Package: mypkg\nTitle: Example\n")

    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError) as exc_info:
        post_release_cleanup(
            changelog_filepath="CHANGELOG.md",
            version_filepath=str(version_source_missing_version_field),
            description_filepath=str(r_package_description),
            repo="CCBR/mypkg",
            release_tag="v0.2.0",
            pr_branch="release/v0.2.0",
            pr_reviewer="reviewer",
            draft_branch="release-draft",
            debug=False,
        )

    assert "No Version field found in DESCRIPTION file" in str(exc_info.value)


def test_post_release_cleanup_non_r_writes_dev_suffix(
    github_output_file, tmp_path, monkeypatch
):
    changelog_file = tmp_path / "CHANGELOG.md"
    version_file = tmp_path / "VERSION"
    changelog_file.write_text("## actions 0.2.0\n\nnotes\n")
    version_file.write_text("0.2.0\n")

    commands = []

    def _shell_run(command):
        commands.append(command)
        if command.startswith("gh pr create "):
            return "https://example.com/pr"
        return ""

    monkeypatch.setattr("ccbr_actions.release.precommit_run", lambda *_: None)
    monkeypatch.setattr("ccbr_actions.release.shell_run", _shell_run)
    monkeypatch.setattr("ccbr_actions.release.set_output", lambda *_: None)

    monkeypatch.chdir(tmp_path)
    post_release_cleanup(
        changelog_filepath=str(changelog_file),
        version_filepath=str(version_file),
        citation_filepath="not/a/file/CITATION.cff",
        repo="CCBR/actions",
        release_tag="v0.2.0",
        pr_branch="release/v0.2.0",
        pr_reviewer="reviewer",
        draft_branch="release-draft",
        debug=False,
    )

    assert version_file.read_text() == "0.2.0-dev\n"
    assert any(cmd.startswith("gh pr create ") for cmd in commands)
    assert any(cmd.startswith("git add ") for cmd in commands)
    assert any("git commit -m" in cmd for cmd in commands)


@pytest.mark.parametrize(
    ("version", "changelog", "citation", "reason"),
    [
        (
            "0.9.3-dev",
            "## actions development version\n\nnotes\n\n## actions 0.9.3\n",
            None,
            "version file",
        ),
        (
            "0.9.4",
            "## actions Development Version\n\nnotes\n",
            None,
            "development heading",
        ),
        (
            "0.9.4",
            "## actions 0.9.3\n\nnotes\n",
            None,
            "release heading",
        ),
        (
            "0.9.4",
            "## actions 0.9.40\n\nnotes\n\n## actions 0.9.4\n",
            None,
            "release heading",
        ),
        (
            "0.9.4",
            "## actions 0.9.4.9000\n\nnotes\n\n## actions 0.9.4\n",
            None,
            "release heading",
        ),
        (
            "0.9.4",
            "## actions 0.9.4-rc.1\n\nnotes\n",
            None,
            "release heading",
        ),
        (
            "0.9.4",
            "## actions 0.9.4\n\nnotes\n",
            "version: v0.9.3\n",
            "citation version",
        ),
    ],
)
def test_post_release_cleanup_rejects_unprepared_release(
    github_output_file, tmp_path, monkeypatch, version, changelog, citation, reason
):
    changelog_file = tmp_path / "CHANGELOG.md"
    version_file = tmp_path / "VERSION"
    citation_file = tmp_path / "CITATION.cff"
    changelog_file.write_text(changelog)
    version_file.write_text(f"{version}\n")
    if citation is not None:
        citation_file.write_text(citation)

    commands = []
    monkeypatch.setattr("ccbr_actions.release.shell_run", commands.append)
    monkeypatch.setattr("ccbr_actions.release.precommit_run", commands.append)
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ValueError, match=reason):
        post_release_cleanup(
            repo="CCBR/actions",
            release_tag="v0.9.4",
            pr_branch="release/v0.9.4",
            pr_reviewer="reviewer",
        )

    assert changelog_file.read_text() == changelog
    assert version_file.read_text() == f"{version}\n"
    if citation is not None:
        assert citation_file.read_text() == citation
    assert commands == []


def test_post_release_cleanup_rejects_unprepared_r_release(
    github_output_file, tmp_path, monkeypatch
):
    news_file = tmp_path / "NEWS.md"
    description_file = tmp_path / "DESCRIPTION"
    news = "## mypkg development version\n\nnotes\n"
    description = "Package: mypkg\nVersion: 0.9.3.9000\n"
    news_file.write_text(news)
    description_file.write_text(description)
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ValueError, match="version file"):
        post_release_cleanup(repo="CCBR/mypkg", release_tag="v0.9.4")

    assert news_file.read_text() == news
    assert description_file.read_text() == description


def test_validate_post_release_files_rejects_invalid_tag():
    with pytest.raises(ValueError, match="not a semantic version"):
        validate_post_release_files(release_tag="latest")


def test_validate_post_release_files_rejects_empty_development_header(
    tmp_path, monkeypatch
):
    (tmp_path / "CHANGELOG.md").write_text("## actions 0.9.4\n")
    (tmp_path / "VERSION").write_text("0.9.4\n")
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ValueError, match="development header must not be empty"):
        validate_post_release_files(release_tag="v0.9.4", dev_header="")


def test_validate_post_release_files_rejects_non_mapping_citation(
    tmp_path, monkeypatch
):
    (tmp_path / "CHANGELOG.md").write_text("## actions 0.9.4\n")
    (tmp_path / "VERSION").write_text("0.9.4\n")
    (tmp_path / "CITATION.cff").write_text("[]\n")
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ValueError, match="must be a YAML mapping"):
        validate_post_release_files(release_tag="v0.9.4")


def test_validate_post_release_files_uses_r_package_paths(tmp_path, monkeypatch):
    (tmp_path / "DESCRIPTION").write_text("Package: mypkg\nVersion: 0.9.4\n")
    (tmp_path / "NEWS.md").write_text("## mypkg 0.9.4\n")
    monkeypatch.chdir(tmp_path)

    assert validate_post_release_files(release_tag="v0.9.4") == "0.9.4"


@pytest.mark.parametrize(
    ("news_version", "valid"),
    [("0.9.4", True), ("0.9.3", False)],
)
def test_validate_post_release_files_supports_plain_text_news_fallback(
    tmp_path, monkeypatch, news_version, valid
):
    (tmp_path / "DESCRIPTION").write_text("Package: mypkg\nVersion: 0.9.4\n")
    (tmp_path / "NEWS").write_text(f"Changes in version {news_version}\n\nnotes\n")
    monkeypatch.chdir(tmp_path)

    if valid:
        assert validate_post_release_files(release_tag="v0.9.4") == "0.9.4"
    else:
        with pytest.raises(ValueError, match="latest release heading"):
            validate_post_release_files(release_tag="v0.9.4")


@pytest.mark.parametrize(
    ("heading", "dev_header"),
    [
        ("Changes in version development version", "development version"),
        ("  changes in version PENDING", "pending"),
    ],
)
def test_post_release_cleanup_rejects_plain_text_news_development_heading(
    github_output_file, tmp_path, monkeypatch, heading, dev_header
):
    news_file = tmp_path / "NEWS"
    description_file = tmp_path / "DESCRIPTION"
    news = f"{heading}\n\nunreleased notes\n\nChanges in version 0.9.4\n\nnotes\n"
    description = "Package: mypkg\nVersion: 0.9.4\n"
    news_file.write_text(news)
    description_file.write_text(description)
    commands = []
    monkeypatch.setattr("ccbr_actions.release.shell_run", commands.append)
    monkeypatch.setattr("ccbr_actions.release.precommit_run", commands.append)
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ValueError, match="development heading"):
        post_release_cleanup(
            repo="CCBR/mypkg", release_tag="v0.9.4", dev_header=dev_header
        )

    assert news_file.read_text() == news
    assert description_file.read_text() == description
    assert commands == []


@pytest.mark.parametrize(
    ("release_tag", "version", "heading", "expected"),
    [
        ("v0.9.4", "v0.9.4", "[0.9.4] - 2026-11-25", "0.9.4-dev"),
        ("v0.9.4", "0.9.4", "actions 0.9.4.", "0.9.4-dev"),
        ("v0.9.4-rc.1", "0.9.4-rc.1", "[0.9.4-rc.1]", "0.9.4-rc.1-dev"),
    ],
)
def test_post_release_cleanup_accepts_prepared_release(
    github_output_file, tmp_path, monkeypatch, release_tag, version, heading, expected
):
    changelog_file = tmp_path / "CHANGELOG.md"
    version_file = tmp_path / "VERSION"
    citation_file = tmp_path / "CITATION.cff"
    changelog_file.write_text(f"# Changelog\n\n## {heading}\n\nnotes\n")
    version_file.write_text(f"{version}\n")
    citation_file.write_text(f"version: {release_tag}\n")
    monkeypatch.setattr("ccbr_actions.release.shell_run", lambda *_: "")
    monkeypatch.setattr("ccbr_actions.release.precommit_run", lambda *_: None)
    monkeypatch.chdir(tmp_path)

    post_release_cleanup(repo="CCBR/actions", release_tag=release_tag)

    assert version_file.read_text() == f"{expected}\n"
    assert changelog_file.read_text().startswith(
        f"## actions development version\n\n# Changelog\n\n## {heading}"
    )


def test_post_release_action_checks_metadata_before_replacing_branch(tmp_path):
    action_file = Path(__file__).resolve().parents[1] / "post-release" / "action.yml"
    action = yaml.safe_load(action_file.read_text())
    steps = action["runs"]["steps"]
    validation_index = next(
        index
        for index, step in enumerate(steps)
        if "validate_post_release_files" in step.get("run", "")
    )
    delete_index = next(
        index
        for index, step in enumerate(steps)
        if "git push origin --delete" in step.get("run", "")
    )

    assert validation_index < delete_index

    (tmp_path / "VERSION").write_text("0.9.3-dev\n")
    (tmp_path / "CHANGELOG.md").write_text("## actions 0.9.4\n\nnotes\n")
    env = os.environ.copy()
    env.update(
        {
            "GITHUB_WORKSPACE": str(tmp_path),
            "RELEASE_TAG": "v0.9.4",
            "CHANGELOG_FILEPATH": "CHANGELOG.md",
            "VERSION_FILEPATH": "VERSION",
            "CITATION_FILEPATH": "CITATION.cff",
            "DESCRIPTION_FILEPATH": "DESCRIPTION",
            "DEV_HEADER": "development version",
            "PYTHONPATH": str(action_file.parents[1] / "src"),
        }
    )
    command = [sys.executable, "-c", steps[validation_index]["run"]]
    invalid = subprocess.run(
        command, env=env, capture_output=True, text=True, check=False
    )
    assert invalid.returncode != 0
    assert "version file" in invalid.stderr

    (tmp_path / "VERSION").write_text("0.9.4\n")
    valid = subprocess.run(
        command, env=env, capture_output=True, text=True, check=False
    )
    assert valid.returncode == 0, valid.stderr


def test_post_release_cleanup_no_citation(github_output_file, data_dir_rel):
    output = exec_in_context(
        post_release_cleanup,
        changelog_filepath=str(data_dir_rel / "example_changelog.md"),
        version_filepath=str(data_dir_rel / "VERSION"),
        citation_filepath="not/a/file/CITATION.cff",
        debug=True,
    )
    assert "CITATION.cff" not in output
    assert str(data_dir_rel / "example_changelog.md") in output
    assert str(data_dir_rel / "VERSION") in output
    assert POST_RELEASE_PR_CREATE_COMMAND in output
    assert "git push origin --delete release-draft || echo" in output


def test_push_release_draft_branch_non_debug(monkeypatch):
    commands = []
    monkeypatch.setattr(
        "ccbr_actions.release.shell_run", lambda command: commands.append(command) or ""
    )
    push_release_draft_branch(
        release_branch="release-draft",
        pr_ref_name="feature/branch",
        next_version="v0.2.0",
        files=["CHANGELOG.md", "VERSION"],
        debug=False,
    )
    assert len(commands) == 1
    assert "git push --set-upstream origin release-draft" in commands[0]


def test_create_release_draft_non_debug(monkeypatch):
    commands = []

    def fake_shell_run(command, **kwargs):
        commands.append(command)
        if command.startswith("gh api "):
            return json.dumps(
                [
                    {
                        "ref": "refs/tags/v0.2.0",
                        "object": {"type": "commit", "sha": "abc123"},
                    }
                ]
            ), ""
        return "https://example.com/release"

    monkeypatch.setattr("ccbr_actions.release.shell_run", fake_shell_run)
    release_url = create_release_draft(
        release_branch="release-draft",
        next_version="v0.2.0",
        release_notes_filepath=".github/latest-release.md",
        release_target="abc123",
        repo="CCBR/actions",
        debug=False,
    )
    assert release_url == "https://example.com/release"
    assert len(commands) == 2


def test_set_release_version(github_output_file):
    exec_in_context(
        set_release_version,
        next_version_manual="v1.0.0",
        next_version_convco="v1.0.0",
        current_version="v0.9.10",
        gh_event_name="push",
    )
    output = github_output_file.read_text()
    assert "NEXT_VERSION" in output
    assert "v1.0.0" in output
    assert "NEXT_STRICT" in output
    assert "1.0.0" in output
