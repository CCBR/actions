import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests
import yaml
from ccbr_tools.shell import exec_in_context

from ccbr_actions.actions import (
    _wait_for_workflow_run,
    set_output,
    trigger_workflow,
    use_github_action,
)


@pytest.mark.parametrize(
    ("base_tag", "latest_tag", "api_status", "expected_tag"),
    [
        ("", "v2.7.0", "0", "v2.7.0"),
        ("", "", "0", ""),
        ("v3.0.0-alpha.1", "v2.7.0", "1", "v3.0.0-alpha.1"),
        ("", "", "1", None),
        ("not a tag", "", "0", None),
    ],
)
def test_draft_release_baseline(
    tmp_path, base_tag, latest_tag, api_status, expected_tag
):
    action_path = Path(__file__).resolve().parents[1] / "draft-release" / "action.yml"
    steps = yaml.safe_load(action_path.read_text())["runs"]["steps"]
    baseline = next(step for step in steps if step.get("id") == "baseline")
    semver = next(step for step in steps if step.get("id") == "semver")
    output = tmp_path / "github_output"
    gh = tmp_path / "gh"
    gh.write_text(
        "#!/bin/bash\n"
        '[[ "$*" == *"latestRelease { tagName }"* ]] || exit 2\n'
        'printf "%s\\n" "$LATEST_TAG"\n'
        'exit "$API_STATUS"\n'
    )
    gh.chmod(0o700)

    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", baseline["run"]],
        env={
            **os.environ,
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "BASE_TAG": base_tag,
            "GITHUB_REPOSITORY": "CCBR/example",
            "GITHUB_OUTPUT": str(output),
            "LATEST_TAG": latest_tag,
            "API_STATUS": api_status,
        },
        check=False,
        capture_output=True,
        text=True,
    )

    assert steps.index(baseline) < steps.index(semver)
    assert semver["with"]["fromTag"] == "${{ steps.baseline.outputs.tag }}"
    if expected_tag is None:
        assert result.returncode == 1
        assert not output.exists()
    else:
        assert result.returncode == 0, result.stderr
        assert output.read_text() == f"tag={expected_tag}\n"


def test_use_github_action(tmp_path):
    yml_path = tmp_path / "docs-mkdocs.yml"
    use_github_action(name="docs-mkdocs", save_as=yml_path)
    assert yml_path.exists()


def test_use_github_action_error():
    with pytest.raises(FileNotFoundError) as exc_info:
        use_github_action(name="not_an_action")
    assert "Failed to download" in str(exc_info.value)


def test_set_output(tmp_path):
    output_file = tmp_path / "github_output.txt"
    os.environ["TEST_GITHUB_OUTPUT"] = str(output_file)
    try:
        exec_in_context(
            set_output,
            "NAME",
            "VALUE",
            environ="TEST_GITHUB_OUTPUT",
        )
    finally:
        del os.environ["TEST_GITHUB_OUTPUT"]

    output_text = output_file.read_text()
    assert "NAME<<" in output_text
    assert "VALUE" in output_text


def test_trigger_workflow_debug():
    url, _headers, _data = trigger_workflow(
        workflow_name="test_workflow.yml",
        branch="dev",
        repo="CCBR/actions",
        inputs={"input1": "value1", "input2": "value2"},
        debug=True,
    )
    assert (
        url
        == "https://api.github.com/repos/CCBR/actions/actions/workflows/test_workflow.yml/dispatches"
    )


@pytest.mark.parametrize("status_code", [200, 204])
def test_trigger_workflow_uses_gh_token(monkeypatch, recwarn, status_code):
    monkeypatch.setenv("GH_TOKEN", "action-token")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    calls = []

    def fake_github_api_post(url, token, json):
        calls.append((url, token, json))
        return SimpleNamespace(status_code=status_code)

    monkeypatch.setattr("ccbr_actions.actions.github_api_post", fake_github_api_post)

    response = trigger_workflow(
        workflow_name="auto-format.yml",
        branch="release-draft",
        repo="CCBR/actions",
    )

    assert response.status_code == status_code
    assert not recwarn
    assert calls == [
        (
            "https://api.github.com/repos/CCBR/actions/actions/workflows/auto-format.yml/dispatches",
            "action-token",
            {"ref": "release-draft"},
        )
    ]


def test_trigger_workflow_waits_for_new_run(monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "action-token")
    not_found = requests.Response()
    not_found.status_code = 404
    responses = iter(
        [
            {"id": 11, "status": "in_progress"},
            {"id": 11, "status": "completed", "conclusion": "success"},
        ]
    )
    get_calls = []
    post_calls = []

    def fake_github_api_get(url, token, timeout):
        get_calls.append((url, token))
        if len(get_calls) == 1:
            not_found.raise_for_status()
        return next(responses)

    def fake_github_api_post(url, token, json):
        post_calls.append((url, token, json))
        return SimpleNamespace(status_code=200, json=lambda: {"workflow_run_id": 11})

    monkeypatch.setattr("ccbr_actions.actions.github_api_get", fake_github_api_get)
    monkeypatch.setattr("ccbr_actions.actions.github_api_post", fake_github_api_post)
    monkeypatch.setattr("ccbr_actions.actions.time.sleep", lambda _: None)

    response = trigger_workflow(
        workflow_name="auto-format.yml",
        branch="release/draft",
        repo="CCBR/actions",
        wait_for_completion=True,
    )

    assert response.status_code == 200
    assert post_calls == [
        (
            "https://api.github.com/repos/CCBR/actions/actions/workflows/auto-format.yml/dispatches",
            "action-token",
            {"ref": "release/draft", "return_run_details": True},
        )
    ]
    assert get_calls == [
        ("https://api.github.com/repos/CCBR/actions/actions/runs/11", "action-token"),
        ("https://api.github.com/repos/CCBR/actions/actions/runs/11", "action-token"),
        ("https://api.github.com/repos/CCBR/actions/actions/runs/11", "action-token"),
    ]


def test_trigger_workflow_does_not_switch_to_an_interleaved_run(monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "action-token")
    responses = iter(
        [
            {
                11: {"id": 11, "status": "in_progress"},
                12: {"id": 12, "status": "completed", "conclusion": "success"},
            },
            {
                11: {
                    "id": 11,
                    "status": "completed",
                    "conclusion": "failure",
                    "html_url": "https://github.com/CCBR/actions/actions/runs/11",
                },
                12: {"id": 12, "status": "completed", "conclusion": "success"},
            },
        ]
    )
    observed_ids = []

    def fake_github_api_get(url, token, timeout):
        run_id = int(url.rsplit("/", 1)[1])
        observed_ids.append(run_id)
        return next(responses)[run_id]

    monkeypatch.setattr("ccbr_actions.actions.github_api_get", fake_github_api_get)
    monkeypatch.setattr(
        "ccbr_actions.actions.github_api_post",
        lambda **_: SimpleNamespace(
            status_code=200, json=lambda: {"workflow_run_id": 11}
        ),
    )
    monkeypatch.setattr("ccbr_actions.actions.time.sleep", lambda _: None)

    with pytest.raises(RuntimeError, match="failed for branch 'release-draft'"):
        trigger_workflow(
            workflow_name="auto-format.yml",
            branch="release-draft",
            repo="CCBR/actions",
            wait_for_completion=True,
        )

    assert observed_ids == [11, 11]


@pytest.mark.parametrize(
    ("status_code", "payload"),
    [
        (204, None),
        (200, {}),
        (200, {"workflow_run_id": True}),
        (200, {"workflow_run_id": -1}),
    ],
)
def test_trigger_workflow_rejects_missing_run_id(monkeypatch, status_code, payload):
    monkeypatch.setattr(
        "ccbr_actions.actions.github_api_post",
        lambda **_: SimpleNamespace(status_code=status_code, json=lambda: payload),
    )
    with pytest.raises(RuntimeError, match="run ID"):
        trigger_workflow(
            workflow_name="auto-format.yml",
            branch="release-draft",
            repo="CCBR/actions",
            wait_for_completion=True,
        )


def test_trigger_workflow_rejects_invalid_dispatch_response(monkeypatch):
    def invalid_json():
        raise ValueError("invalid JSON")

    monkeypatch.setattr(
        "ccbr_actions.actions.github_api_post",
        lambda **_: SimpleNamespace(status_code=200, json=invalid_json),
    )
    with pytest.raises(RuntimeError, match="invalid dispatch response"):
        trigger_workflow(
            workflow_name="auto-format.yml",
            branch="release-draft",
            repo="CCBR/actions",
            wait_for_completion=True,
        )


def test_trigger_workflow_raises_if_dispatch_is_rejected(monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "action-token")
    monkeypatch.setattr(
        "ccbr_actions.actions.github_api_post",
        lambda **_: type(
            "Response", (), {"status_code": 401, "text": "Requires authentication"}
        )(),
    )

    with (
        pytest.warns(UserWarning, match="Requires authentication"),
        pytest.raises(RuntimeError, match="HTTP 401"),
    ):
        trigger_workflow(
            workflow_name="auto-format.yml",
            branch="release-draft",
            repo="CCBR/actions",
            wait_for_completion=True,
        )


def test_wait_for_workflow_run_times_out():
    with pytest.raises(TimeoutError, match="Timed out waiting"):
        _wait_for_workflow_run(
            workflow_name="auto-format.yml",
            branch="release-draft",
            repo="CCBR/actions",
            run_id=11,
            token="action-token",
            timeout_seconds=0,
        )


@pytest.mark.parametrize(
    "status_codes",
    [[403], [200, 404], [404] * 5],
    ids=["forbidden", "not-found-after-visible", "never-visible"],
)
def test_wait_for_workflow_run_propagates_http_errors(monkeypatch, status_codes):
    statuses = iter(status_codes)
    sleeps = []

    def get_run(url, token, timeout):
        response = requests.Response()
        response.status_code = next(statuses)
        response.raise_for_status()
        return {"status": "in_progress"}

    monkeypatch.setattr("ccbr_actions.actions.github_api_get", get_run)
    monkeypatch.setattr("ccbr_actions.actions.time.sleep", sleeps.append)

    with pytest.raises(requests.HTTPError) as exc_info:
        _wait_for_workflow_run(
            workflow_name="auto-format.yml",
            branch="release-draft",
            repo="CCBR/actions",
            run_id=11,
            token="action-token",
        )

    assert exc_info.value.response.status_code == status_codes[-1]
    assert sleeps == [15] * (len(status_codes) - 1)


def test_wait_for_workflow_run_limits_requests_and_sleeps(monkeypatch):
    clock = [100]
    request_timeouts = []
    sleeps = []

    def monotonic():
        return clock[0]

    def sleep(seconds):
        sleeps.append(seconds)
        clock[0] += seconds

    def get_run(url, token, timeout):
        request_timeouts.append(timeout)
        clock[0] += 3
        return {"status": "in_progress"}

    monkeypatch.setattr(
        "ccbr_actions.actions.time", SimpleNamespace(monotonic=monotonic, sleep=sleep)
    )
    monkeypatch.setattr("ccbr_actions.actions.github_api_get", get_run)

    with pytest.raises(TimeoutError, match="Timed out waiting"):
        _wait_for_workflow_run(
            workflow_name="auto-format.yml",
            branch="release-draft",
            repo="CCBR/actions",
            run_id=11,
            token="action-token",
            timeout_seconds=4,
        )

    assert request_timeouts == [4]
    assert sleeps == [1]


def test_wait_for_workflow_run_reports_request_timeout(monkeypatch):
    def get_run(url, token, timeout):
        raise requests.Timeout("no response")

    monkeypatch.setattr("ccbr_actions.actions.github_api_get", get_run)

    with pytest.raises(TimeoutError, match="Timed out waiting") as exc_info:
        _wait_for_workflow_run(
            workflow_name="auto-format.yml",
            branch="release-draft",
            repo="CCBR/actions",
            run_id=11,
            token="action-token",
        )

    assert isinstance(exc_info.value.__cause__, requests.Timeout)


WORKFLOW_FILES = (".github/workflows/auto-format.yml", "examples/auto-format.yml")


def _auto_format_steps(workflow_file):
    path = Path(__file__).resolve().parents[1] / workflow_file
    return yaml.safe_load(path.read_text())["jobs"]["auto-format"]["steps"]


@pytest.mark.parametrize("workflow_file", WORKFLOW_FILES)
def test_auto_format_rechecks_hook_failures(workflow_file, tmp_path):
    steps = _auto_format_steps(workflow_file)
    fix_index = next(
        i
        for i, step in enumerate(steps)
        if step.get("uses", "").startswith("pre-commit/action@")
    )
    validation_index = next(
        i for i, step in enumerate(steps) if step.get("name") == "Validate formatting"
    )
    commit_index = next(
        i for i, step in enumerate(steps) if step.get("name") == "commit & push"
    )
    validation = steps[validation_index]
    assert fix_index < validation_index < commit_index
    assert not validation.get("continue-on-error", False)

    pre_commit = tmp_path / "pre-commit"
    pre_commit.write_text("#!/bin/sh\nexit 1\n")
    pre_commit.chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = f"{tmp_path}{os.pathsep}{env['PATH']}"
    result = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", validation["run"]],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0


@pytest.mark.parametrize("workflow_file", WORKFLOW_FILES)
@pytest.mark.parametrize("failure", [None, "commit", "push"])
def test_auto_format_commit_and_push_failures(workflow_file, failure, tmp_path):
    repo_path = tmp_path / "repo"
    repo_path.mkdir()
    env = os.environ.copy()
    env["GIT_CONFIG_GLOBAL"] = str(tmp_path / "global-gitconfig")
    env["GIT_CONFIG_NOSYSTEM"] = "1"

    def git(*args):
        return subprocess.run(
            ["git", *args],
            cwd=repo_path,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )

    git("init", "-q")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.com")
    tracked = repo_path / "tracked.txt"
    tracked.write_text("before\n")
    git("add", "tracked.txt")
    git("commit", "-qm", "initial")
    if failure:
        tracked.write_text("after\n")
    if failure == "commit":
        hook = repo_path / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)

    script = next(
        step["run"]
        for step in _auto_format_steps(workflow_file)
        if step.get("name") == "commit & push"
    )
    result = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", script],
        cwd=repo_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if failure:
        assert result.returncode != 0, (result.stdout, result.stderr)
    else:
        assert result.returncode == 0, (result.stdout, result.stderr)
        assert not result.stderr
    assert int(git("rev-list", "--count", "HEAD").stdout) == (
        2 if failure == "push" else 1
    )


@pytest.mark.skipif(
    "GITHUB_TOKEN" not in os.environ,
    reason="this will fail when GITHUB_TOKEN is not an envvar",
)
def test_trigger_workflow():
    response = trigger_workflow(
        workflow_name="hello.yml", branch="main", repo="CCBR/actions", debug=False
    )
    assert response.status_code == 204
