"""Exercise the TargetDate action script with mocked GitHub GraphQL responses."""

import json
import subprocess
from pathlib import Path

import pytest
import yaml

ACTION = Path(__file__).resolve().parents[1] / "set-project-target-date" / "action.yml"
HARNESS = r"""
const fs = require('fs');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const calls = [];
const warnings = [];
let page = 0;
const github = { graphql: async (query, variables) => {
  calls.push({query, variables});
  if (query.includes('mutation')) {
    if (input.failMutation) throw new Error('mutation failed');
    return {};
  }
  return input.pages[page++];
}};
const core = {info: () => {}, warning: message => warnings.push(message)};
const run = new (Object.getPrototypeOf(async function(){}).constructor)(
  'github', 'context', 'core', input.script
);
run(github, input.context, core).then(
  () => console.log(JSON.stringify({calls, warnings})),
  error => { console.log(JSON.stringify({calls, warnings, error: error.message})); }
);
"""


def run_action(event, payload, pages=None, fail_mutation=False):
    """Run the actual action script against deterministic mock API responses."""
    script = yaml.safe_load(ACTION.read_text())["runs"]["steps"][0]["with"]["script"]
    result = subprocess.run(
        ["node", "-e", HARNESS],
        input=json.dumps(
            {
                "script": script,
                "context": {"eventName": event, "payload": payload},
                "pages": pages or [],
                "failMutation": fail_mutation,
            }
        ),
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(result.stdout)


def page(items, cursor=None):
    """Construct a project membership page."""
    return {
        "node": {
            "projectItems": {
                "nodes": items,
                "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor},
            }
        }
    }


def project_item(item_id, field):
    """Construct a project item with the requested field."""
    return {
        "id": item_id,
        "project": {"id": f"project-{item_id}", "title": item_id, "field": field},
    }


@pytest.mark.parametrize(
    ("event", "payload", "date"),
    [
        (
            "issues",
            {"issue": {"node_id": "issue", "closed_at": "2025-01-02T23:59:00Z"}},
            "2025-01-02",
        ),
        (
            "pull_request",
            {
                "pull_request": {
                    "node_id": "pr",
                    "merged": True,
                    "merged_at": "2025-02-03T00:01:00Z",
                }
            },
            "2025-02-03",
        ),
        (
            "pull_request_target",
            {
                "pull_request": {
                    "node_id": "pr",
                    "merged": True,
                    "merged_at": "2025-02-03T00:01:00Z",
                }
            },
            "2025-02-03",
        ),
    ],
)
def test_updates_every_eligible_project(event, payload, date):
    """Update all pages, skip missing or non-date fields, and use event date."""
    field = {"id": "field", "dataType": "DATE"}
    result = run_action(
        event,
        {"action": "closed", **payload},
        [
            page([project_item("one", field), project_item("missing", None)], "next"),
            page(
                [
                    project_item("wrong", {"dataType": "TEXT"}),
                    project_item("two", field),
                ]
            ),
        ],
    )
    assert "error" not in result
    queries = [call for call in result["calls"] if "mutation" not in call["query"]]
    updates = [
        call["variables"] for call in result["calls"] if "mutation" in call["query"]
    ]
    assert [query["variables"]["cursor"] for query in queries] == [None, "next"]
    assert updates == [
        {"project": "project-one", "item": "one", "field": "field", "date": date},
        {"project": "project-two", "item": "two", "field": "field", "date": date},
    ]
    assert len(result["warnings"]) == 2


def test_unmerged_pull_request_is_ignored():
    """Closing a PR without merging must not mutate projects."""
    result = run_action(
        "pull_request", {"action": "closed", "pull_request": {"merged": False}}
    )
    assert result["calls"] == []
    assert "error" not in result


def test_no_projects_is_a_noop():
    """An issue without project memberships succeeds."""
    result = run_action(
        "issues",
        {
            "action": "closed",
            "issue": {"node_id": "issue", "closed_at": "2025-01-02T00:00:00Z"},
        },
        [page([])],
    )
    assert len(result["calls"]) == 1
    assert "error" not in result


@pytest.mark.parametrize(
    ("event", "payload", "pages", "fail_mutation", "error"),
    [
        ("issues", {"action": "opened"}, [], False, "closed events"),
        (
            "issues",
            {"action": "closed", "issue": {"node_id": "issue"}},
            [],
            False,
            "timestamp",
        ),
        (
            "issues",
            {
                "action": "closed",
                "issue": {"node_id": "issue", "closed_at": "2025-01-02T00:00:00Z"},
            },
            [{"node": None}],
            False,
            "Could not retrieve",
        ),
        (
            "issues",
            {
                "action": "closed",
                "issue": {"node_id": "issue", "closed_at": "2025-01-02T00:00:00Z"},
            },
            [page([project_item("one", {"id": "field", "dataType": "DATE"})])],
            True,
            "mutation failed",
        ),
    ],
)
def test_failures_are_reported(event, payload, pages, fail_mutation, error):
    """Invalid events, missing data and API errors must fail the action."""
    result = run_action(event, payload, pages, fail_mutation)
    assert error in result["error"]
