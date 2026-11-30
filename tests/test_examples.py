"""Validate the published example workflow contracts."""

import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = sorted(
    list((REPOSITORY_ROOT / "examples").glob("*.yml"))
    + list((REPOSITORY_ROOT / "examples").glob("*.yaml"))
)
ACTION_REFERENCE = re.compile(r"CCBR/actions/([^@\s]+)@([^\s]+)")


def _iter_steps(value):
    """Yield workflow step mappings from nested workflow data."""
    if isinstance(value, dict):
        if "uses" in value:
            yield value
        for nested_value in value.values():
            yield from _iter_steps(nested_value)
    elif isinstance(value, list):
        for nested_value in value:
            yield from _iter_steps(nested_value)


def test_examples_reference_declared_inputs_and_required_values():
    """Every example input should be declared and satisfy required metadata."""
    for example in EXAMPLES:
        workflow = yaml.safe_load(example.read_text())
        steps = list(_iter_steps(workflow))
        for action_name, action_ref in ACTION_REFERENCE.findall(example.read_text()):
            action_path = REPOSITORY_ROOT / action_name / "action.yml"
            assert action_path.is_file(), f"{example}: {action_name}@{action_ref}"
            action = yaml.safe_load(action_path.read_text())
            action_inputs = action.get("inputs", {})
            matching_steps = [
                step
                for step in steps
                if step.get("uses") == f"CCBR/actions/{action_name}@{action_ref}"
            ]
            assert matching_steps
            for step in matching_steps:
                supplied_inputs = step.get("with", {})
                unknown_inputs = set(supplied_inputs) - set(action_inputs)
                assert not unknown_inputs, (
                    f"{example}: unknown inputs for {action_name}: {unknown_inputs}"
                )
                for input_name, metadata in action_inputs.items():
                    if metadata.get("required") and "default" not in metadata:
                        assert input_name in supplied_inputs, (
                            f"{example}: missing required input {input_name}"
                        )


def test_docs_examples_glob_both_workflow_extensions():
    """The examples page must include both supported workflow extensions."""
    docs_source = (REPOSITORY_ROOT / "docs/examples.qmd").read_text()
    assert 'glob("../examples/*.yml")' in docs_source
    assert 'glob("../examples/*.yaml")' in docs_source


def test_auto_format_example_supports_manual_dispatch():
    """Manual dispatches must avoid push/PR-only change detection and update metadata."""
    workflow = yaml.safe_load(
        (REPOSITORY_ROOT / "examples" / "auto-format.yml").read_text()
    )
    steps = workflow["jobs"]["auto-format"]["steps"]
    changed_files = next(step for step in steps if step.get("id") == "changed-files")
    convert_citation = next(
        step
        for step in steps
        if step.get("uses", "").startswith(
            "citation-file-format/cffconvert-github-action@"
        )
    )
    assert changed_files["if"] == "${{ github.event_name != 'workflow_dispatch' }}"
    assert convert_citation["if"] == (
        "${{ hashFiles('CITATION.cff') != '' && "
        "(github.event_name == 'workflow_dispatch' || "
        "steps.changed-files.outputs.matched_files != '') }}"
    )


def test_draft_release_workflows_serialize_on_the_release_branch():
    """Both release workflow copies must share a concurrency group across refs."""
    expected_concurrency = {
        "group": "draft-release-${{ github.repository }}-release-draft",
        "cancel-in-progress": False,
    }
    for path in (
        REPOSITORY_ROOT / ".github" / "workflows" / "draft-release.yml",
        REPOSITORY_ROOT / "examples" / "draft-release.yml",
    ):
        workflow = yaml.safe_load(path.read_text())
        assert workflow["concurrency"] == expected_concurrency


def test_build_docker_dispatch_app_token_has_required_permissions():
    """The app token supports publishing and the workflow's repository writes."""
    path = REPOSITORY_ROOT / "examples" / "build-docker-dispatch.yml"
    workflow = yaml.safe_load(path.read_text())
    token_step = next(
        step
        for step in _iter_steps(workflow)
        if step.get("uses", "").startswith("actions/create-github-app-token@")
    )
    for permission in ("packages", "contents", "pull-requests"):
        assert token_step["with"][f"permission-{permission}"] == "write"


def test_build_docker_dispatch_pr_body_preserves_path(tmp_path):
    workflow = yaml.safe_load(
        (REPOSITORY_ROOT / "examples" / "build-docker-dispatch.yml").read_text()
    )
    script = next(
        step["run"]
        for step in workflow["jobs"]["build-docker"]["steps"]
        if step.get("name") == "Open PR w/ new Dockerfile"
    )
    dockerfile_path = "images/Dockerfile with spaces $(printf injected)"
    gh = tmp_path / "gh"
    gh.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$GH_ARGS"\n')
    gh.chmod(0o755)
    args_file = tmp_path / "args.txt"
    env = os.environ.copy()
    env["PATH"] = f"{tmp_path}{os.pathsep}{env['PATH']}"
    env["GH_ARGS"] = str(args_file)
    env["DOCKER_IMAGE_NAME"] = "image"
    env["DOCKER_IMAGE_TAG"] = "latest"
    env["DOCKERFILE_PATH"] = dockerfile_path
    subprocess.run(
        ["bash", "-e", "-c", script], env=env, check=True, capture_output=True
    )

    args = args_file.read_text().splitlines()
    assert args[args.index("--body") + 1] == (
        f"Adds a Dockerfile located at `{dockerfile_path}`."
    )


@pytest.mark.parametrize("step_name", ["Dry-run", "Lint"])
def test_snakemake_example_handles_checkout_path_with_spaces(tmp_path, step_name):
    workflow = yaml.safe_load(
        (REPOSITORY_ROOT / "examples" / "build-snakemake.yml").read_text()
    )
    script = next(
        step["run"]
        for step in workflow["jobs"]["dryrun-lint"]["steps"]
        if step.get("name") == step_name
    )
    docker = tmp_path / "docker"
    docker.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$DOCKER_ARGS"\n')
    docker.chmod(0o755)
    repo_path = tmp_path / "checkout with spaces"
    repo_path.mkdir()
    args_file = tmp_path / "docker-args.txt"
    env = os.environ.copy()
    env["PATH"] = f"{tmp_path}{os.pathsep}{env['PATH']}"
    env["DOCKER_ARGS"] = str(args_file)
    subprocess.run(
        ["bash", "-e", "-c", script],
        cwd=repo_path,
        env=env,
        check=True,
        capture_output=True,
    )

    args = args_file.read_text().splitlines()
    assert args[args.index("-v") + 1] == f"{repo_path}:/opt2"


def test_nextflow_example_handles_singularity_paths_with_spaces(tmp_path):
    workflow = yaml.safe_load(
        (REPOSITORY_ROOT / "examples" / "build-nextflow.yml").read_text()
    )
    script = next(
        step["run"]
        for step in workflow["jobs"]["test"]["steps"]
        if step.get("name") == "Set up Singularity"
    )
    cache_dir = tmp_path / "cache with spaces"
    library_dir = tmp_path / "library with spaces"
    env = os.environ.copy()
    env["NXF_SINGULARITY_CACHEDIR"] = str(cache_dir)
    env["NXF_SINGULARITY_LIBRARYDIR"] = str(library_dir)
    subprocess.run(
        ["bash", "-e", "-c", script],
        cwd=tmp_path,
        env=env,
        check=True,
        capture_output=True,
    )
    assert cache_dir.is_dir()
    assert library_dir.is_dir()
