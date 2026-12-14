import os

import pytest
from ccbr_tools.shell import exec_in_context

from ccbr_actions.actions import use_github_action
from ccbr_actions.docs import (
    action_markdown_desc,
    action_markdown_header,
    action_markdown_io,
    get_docs_version,
    parse_action_yaml,
    set_docs_version,
)


def test_parse_action_yaml(tmp_path):
    yml_filepath = tmp_path / "docs-mkdocs.yml"
    use_github_action(name="docs-mkdocs", save_as=yml_filepath)
    action_dict = parse_action_yaml(yml_filepath)

    assert action_dict.get("name") == "docs"


def test_action_markdown_desc():
    action_dict = parse_action_yaml("mkdocs-mike/action.yml")
    assert action_markdown_desc(action_dict).startswith(
        "**`mkdocs-mike`** - Deploy documentation to github pages using mkdocs + mike\n"
    )


def test_action_markdown_header():
    action_dict = parse_action_yaml("mkdocs-mike/action.yml")
    assert action_markdown_header(action_dict).startswith(
        "# mkdocs-mike\n\nDeploy documentation to github pages using mkdocs + mike\n"
    )


def test_action_markdown_io():
    action_md = action_markdown_io(parse_action_yaml("mkdocs-mike/action.yml"))
    assert "## Inputs\n" in action_md
    assert "## Outputs\n" in action_md
    assert "The version of the docs being deployed." in action_md


def test_action_markdown_io_preserves_multiline_input_description():
    action_md = action_markdown_io(parse_action_yaml("changed-files/action.yml"))
    assert (
        "`comparison-mode`: Comparison mode for collecting changed files." in action_md
    )
    assert (
        "\n    - latest-commit (default): for pull_request, compare head^...head (latest commit only)"
        in action_md
    )
    assert (
        "\n    - event: compare full event range (PR base...head or push before...after)"
        in action_md
    )


def test_draft_release_manual_version_tolerates_no_semver_bump():
    action_dict = parse_action_yaml("draft-release/action.yml")
    semver_step = next(
        step for step in action_dict["runs"]["steps"] if step.get("id") == "semver"
    )
    manual_version_behavior = "${{ inputs.version-tag != '' && 'current' || 'error' }}"

    assert semver_step["with"]["noNewCommitBehavior"] == manual_version_behavior
    assert semver_step["with"]["noVersionBumpBehavior"] == manual_version_behavior


def test_get_docs_version():
    with pytest.warns(UserWarning) as record1:
        result1 = get_docs_version(repo="CCBR/CCBR_NextflowTemplate")
    assert result1 == ("dev", "")
    assert "No latest release found" in str(record1[0].message.args[0])


@pytest.mark.parametrize("release_tag", [None, "v3.0.0-alpha.1", "v3.0.0"])
def test_get_docs_version_without_latest_release(monkeypatch, release_tag):
    monkeypatch.setattr("ccbr_actions.docs.get_latest_release_tag", lambda **_: "")
    with pytest.warns(UserWarning, match="No latest release found"):
        assert get_docs_version(repo="CCBR/RENEE_NF", release_tag=release_tag) == (
            "dev",
            "",
        )


def test_get_docs_version_prerelease_with_latest_release(monkeypatch):
    monkeypatch.setattr(
        "ccbr_actions.docs.get_latest_release_tag", lambda **_: "v2.9.0"
    )
    monkeypatch.setattr(
        "ccbr_actions.docs.get_latest_release_hash",
        lambda **_: pytest.fail("release hash should not be looked up"),
    )

    assert get_docs_version(repo="CCBR/RENEE_NF", release_tag="v3.0.0-alpha.1") == (
        "dev",
        "",
    )


def test_get_docs_version_at_latest_stable_release(monkeypatch):
    monkeypatch.setattr(
        "ccbr_actions.docs.get_latest_release_tag", lambda **_: "v3.0.0"
    )
    monkeypatch.setattr(
        "ccbr_actions.docs.get_latest_release_hash", lambda **_: "release-sha"
    )
    monkeypatch.setattr("ccbr_actions.docs.get_current_hash", lambda: "release-sha")

    assert get_docs_version(repo="CCBR/RENEE_NF") == ("3.0", "latest")


def test_get_docs_version_rejects_unrelated_commit(monkeypatch):
    monkeypatch.setattr(
        "ccbr_actions.docs.get_latest_release_tag", lambda **_: "v3.0.0"
    )
    monkeypatch.setattr(
        "ccbr_actions.docs.get_latest_release_hash", lambda **_: "release-sha"
    )
    monkeypatch.setattr("ccbr_actions.docs.get_current_hash", lambda: "unrelated-sha")
    monkeypatch.setattr("ccbr_actions.docs.is_ancestor", lambda **_: False)

    with pytest.raises(
        ValueError,
        match=r"The current commit hash unrelat is not a descendent of the latest release v3\.0\.0 release",
    ):
        get_docs_version(repo="CCBR/RENEE_NF")


def test_get_docs_version_strict():
    with pytest.raises(ValueError) as exc_info:
        get_docs_version(
            repo="CCBR/Tools", release_tag="notAVersion", strict_semver=True
        )
    assert (
        "The major & minor components of the version cannot be determined from the release tag"
        in str(exc_info.value)
    )


def test_get_docs_version_nonsemantic():
    tag1, alias1 = get_docs_version(
        repo="CCBR/HowTos", release_tag="1.0", strict_semver=False
    )
    assert tag1 == "1.0"
    assert alias1 == ""


def test_set_docs_version(tmp_path):
    output_file = tmp_path / "github_output.txt"
    os.environ["TEST_GITHUB_OUTPUT"] = str(output_file)
    try:
        exec_in_context(
            set_docs_version,
            repo="CCBR/Tools",
            environ="TEST_GITHUB_OUTPUT",
        )
    finally:
        del os.environ["TEST_GITHUB_OUTPUT"]

    output_text = output_file.read_text()
    assert "VERSION<<" in output_text
    assert "ALIAS<<" in output_text
