"""
Tests for ccbr_actions.docker_readme_pr module.
"""

import pytest

from ccbr_actions.docker_readme_pr import (
    check_only_docker_readmes_changed,
    is_docker_readme_file,
    is_docker_readme_pr,
    review_docker_readme_pr,
)

TITLE = "docs: 🤖 update readme for nciccbr/crispin_drugz:0.1.0"
README = "drugz/crispin_drugz/0.1.0.README.md"
HEAD_SHA = "abc123"
API = "https://api.github.com/repos/CCBR/Dockers2"
PR_URL = f"{API}/pulls/564"
ISSUE_URL = f"{API}/issues/564"


class MockResponse:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class MockSession:
    """Return payloads keyed by URL, with optional per-(method, URL) statuses."""

    def __init__(self, payloads, statuses=None):
        self.payloads = payloads
        self.statuses = statuses or {}
        self.calls = []

    def request(self, method, url, headers=None, **kwargs):
        self.calls.append((method, url, kwargs))
        status = self.statuses.get((method, url), 200)
        default = {"data": {}} if method == "POST" else {}
        return MockResponse(self.payloads.get(url, default), status)

    def called(self, method, url_part):
        return [c for c in self.calls if c[0] == method and url_part in c[1]]


def _pr(**overrides):
    pr = {
        "node_id": "PR_NODE",
        "state": "open",
        "title": TITLE,
        "user": {"type": "Bot"},
        "head": {"sha": HEAD_SHA, "repo": {"full_name": "CCBR/Dockers2"}},
        "base": {"ref": "main", "repo": {"default_branch": "main"}},
    }
    pr.update(overrides)
    return pr


def _session(pr=None, files=None, reviews=None, comments=None, statuses=None):
    if files is None:
        files = [{"filename": README, "status": "added"}]
    payloads = {
        f"{API}/pulls/564": pr or _pr(),
        f"{API}/pulls/564/files": files,
        f"{API}/pulls/564/reviews": reviews or [],
        f"{API}/issues/564/comments": comments or [],
        f"{API}/commits": [],
    }
    return MockSession(payloads, statuses)


@pytest.mark.parametrize(
    "filename, expected",
    [
        (README, True),
        ("0.1.0-dev.README.md", True),
        ("README.md", False),
        ("drugz/README.md", False),
        ("drugz/.README.md", False),
        ("drugz/crispin_drugz/Dockerfile.0.1.0", False),
    ],
)
def test_is_docker_readme_file(filename, expected):
    assert is_docker_readme_file(filename) is expected


def test_is_docker_readme_pr_requires_title_and_bot():
    assert is_docker_readme_pr(TITLE, "Bot")
    assert not is_docker_readme_pr(TITLE, "User")
    assert not is_docker_readme_pr("docs: update readme", "Bot")


def test_check_only_docker_readmes_changed():
    assert check_only_docker_readmes_changed(
        [{"filename": README, "status": "modified"}]
    )
    assert not check_only_docker_readmes_changed([])
    assert not check_only_docker_readmes_changed(
        [{"filename": README, "status": "removed"}]
    )
    assert not check_only_docker_readmes_changed(
        [
            {"filename": README, "status": "added"},
            {"filename": "drugz/crispin_drugz/Dockerfile.0.1.0", "status": "added"},
        ]
    )


def test_review_approves_and_merges_eligible_pr():
    session = _session()
    assert review_docker_readme_pr("CCBR/Dockers2", 564, session=session) is True
    approvals = session.called("POST", f"{PR_URL}/reviews")
    assert approvals[0][2]["json"]["event"] == "APPROVE"
    assert approvals[0][2]["json"]["commit_id"] == HEAD_SHA
    merges = session.called("PUT", f"{PR_URL}/merge")
    assert merges[0][2]["json"] == {"merge_method": "squash", "sha": HEAD_SHA}
    assert not session.called("POST", f"{ISSUE_URL}/comments")


def test_review_merges_already_approved_pr_without_reapproving():
    session = _session(
        reviews=[
            {
                "id": 1,
                "user": {"login": "ccbr-bot[bot]"},
                "state": "APPROVED",
                "commit_id": HEAD_SHA,
            }
        ]
    )
    assert review_docker_readme_pr("CCBR/Dockers2", 564, session=session) is True
    assert not session.called("POST", f"{PR_URL}/reviews")
    assert session.called("PUT", f"{PR_URL}/merge")


def test_review_enables_auto_merge_when_direct_merge_fails():
    session = _session(statuses={("PUT", f"{API}/pulls/564/merge"): 405})
    session.payloads["https://api.github.com/graphql"] = {
        "data": {
            "enablePullRequestAutoMerge": {
                "pullRequest": {"autoMergeRequest": {"enabledAt": "2026-12-17"}}
            }
        }
    }
    assert review_docker_readme_pr("CCBR/Dockers2", 564, session=session) is True
    assert session.called("POST", "graphql")


def test_review_comments_once_when_merge_and_auto_merge_fail():
    statuses = {
        ("PUT", f"{API}/pulls/564/merge"): 405,
        ("POST", "https://api.github.com/graphql"): 422,
    }
    session = _session(statuses=statuses)
    assert review_docker_readme_pr("CCBR/Dockers2", 564, session=session) is False
    comments = session.called("POST", f"{ISSUE_URL}/comments")
    assert len(comments) == 1
    body = comments[0][2]["json"]["body"]
    assert "could not merge it" in body
    assert f"needs-attention:{HEAD_SHA}" in body

    session = _session(statuses=statuses, comments=[{"body": body}])
    assert review_docker_readme_pr("CCBR/Dockers2", 564, session=session) is False
    assert not session.called("POST", f"{ISSUE_URL}/comments")


@pytest.mark.parametrize(
    "pr, files, reason",
    [
        (_pr(), [{"filename": "README.md", "status": "modified"}], "only Docker"),
        (_pr(user={"type": "User"}), None, "title/author"),
        (
            _pr(head={"sha": HEAD_SHA, "repo": {"full_name": "fork/Dockers2"}}),
            None,
            "not a fork",
        ),
        (
            _pr(base={"ref": "dev", "repo": {"default_branch": "main"}}),
            None,
            "default branch",
        ),
    ],
)
def test_review_requests_human_review_for_ineligible_pr(pr, files, reason):
    session = _session(pr=pr, files=files)
    result = review_docker_readme_pr(
        "CCBR/Dockers2", 564, reviewer="alice", session=session
    )
    assert result is False
    assert not session.called("POST", f"{PR_URL}/reviews")
    assert not session.called("PUT", f"{PR_URL}/merge")
    body = session.called("POST", f"{ISSUE_URL}/comments")[0][2]["json"]["body"]
    assert body.startswith("@alice ")
    assert reason in body
    reviewers = session.called("POST", f"{PR_URL}/requested_reviewers")
    assert reviewers[0][2]["json"] == {"reviewers": ["alice"]}


def test_review_skips_closed_pr():
    session = _session(pr=_pr(state="closed"))
    assert review_docker_readme_pr("CCBR/Dockers2", 564, session=session) is False
    assert [c[0] for c in session.calls] == ["GET"]
