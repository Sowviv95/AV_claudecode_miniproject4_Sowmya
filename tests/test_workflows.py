"""
Integration tests for workflows — TASK 5: Write 3 tests here.

Use unittest.mock to mock MCP calls — never make real API calls in tests.

You must write:
  1. test_morning_brief_structure
  2. test_incident_triage_valid_json
  3. test_incident_triage_degraded

See the task description for the requirements of each test.
"""
import json
import pytest
from unittest.mock import MagicMock, patch

from workflows.morning_brief import MorningBriefWorkflow
from workflows.incident_triage import IncidentTriageWorkflow, ESCALATE_FALLBACK


@pytest.fixture
def mock_config():
    config = MagicMock()
    config.GITHUB_REPO = "owner/repo"
    config.CLAUDE_MODEL = "claude-sonnet-4-20250514"
    return config


@pytest.fixture
def mock_mcp():
    return MagicMock()


SAMPLE_MORNING_RESPONSE = """## PRs_NEEDING_REVIEW
- #42 Fix payments timeout (alice, 11 days open, 1 review)

## OPEN_P0_P1
- #100 Payment crash (P0, assigned to eve, 9 days open)

## OVERNIGHT_DB_ALERTS
- payments: error rate 1.2% vs baseline 0.3% (+300%)

## ACTION_ITEMS
- Review PR #42 which has been open for 11 days
- Investigate P0 issue #100 payment crash
- Check payments service overnight error spike
"""

SAMPLE_TRIAGE_RESPONSE = json.dumps({
    "service": "payments",
    "error_rate_now": 2.5,
    "error_rate_30min_avg": 0.3,
    "likely_cause": "Recent deploy abc123d likely introduced a regression in retry logic.",
    "recent_deploys": ["abc123d: Fix retry logic"],
    "recommended_action": "Rollback commit abc123d and monitor error rates.",
    "escalate": True,
})


@patch("workflows.morning_brief.db_tools")
@patch("workflows.morning_brief.github_tools")
def test_morning_brief_structure(mock_github, mock_db, mock_mcp, mock_config):
    mock_github.get_open_prs.return_value = [
        {"number": 42, "title": "Fix payments timeout", "author": "alice",
         "days_open": 11, "review_count": 1}
    ]
    mock_github.get_priority_issues.return_value = [
        {"number": 100, "title": "Payment crash", "priority": "P0",
         "assignee": "eve", "days_open": 9}
    ]
    mock_db.get_overnight_alerts.return_value = [
        {"service": "payments", "error_rate": 1.2, "baseline": 0.3, "delta_pct": 300.0}
    ]
    mock_mcp.ask.return_value = SAMPLE_MORNING_RESPONSE

    workflow = MorningBriefWorkflow(mcp=mock_mcp, config=mock_config)
    result = workflow.execute()

    assert "## PRs_NEEDING_REVIEW" in result
    assert "## OPEN_P0_P1" in result
    assert "## OVERNIGHT_DB_ALERTS" in result
    assert "## ACTION_ITEMS" in result


@patch("workflows.incident_triage.db_tools")
@patch("workflows.incident_triage.github_tools")
def test_incident_triage_valid_json(mock_github, mock_db, mock_mcp, mock_config):
    mock_db.get_error_rate.return_value = {
        "service": "payments", "error_rate": 0.3, "baseline": 0.1,
        "window_minutes": 30, "requests_total": 10000, "errors_total": 30,
    }
    mock_github.search_recent_commits.return_value = [
        {"sha_short": "abc123d", "author": "grace", "message": "Fix retry logic",
         "timestamp": "2026-04-24T10:00:00Z", "files_changed": 1}
    ]
    mock_github.get_priority_issues.return_value = []
    mock_mcp.ask.return_value = SAMPLE_TRIAGE_RESPONSE

    workflow = IncidentTriageWorkflow(mcp=mock_mcp, config=mock_config)
    result = workflow.execute(service_name="payments")

    assert isinstance(result, dict)
    assert result["service"] == "payments"
    assert isinstance(result["error_rate_now"], float)
    assert isinstance(result["error_rate_30min_avg"], float)
    assert isinstance(result["likely_cause"], str)
    assert isinstance(result["recent_deploys"], list)
    assert isinstance(result["recommended_action"], str)
    assert isinstance(result["escalate"], bool)


@patch("workflows.incident_triage.db_tools")
@patch("workflows.incident_triage.github_tools")
def test_incident_triage_degraded(mock_github, mock_db, mock_mcp, mock_config):
    mock_db.get_error_rate.side_effect = RuntimeError("DB connection refused")
    mock_github.search_recent_commits.return_value = []
    mock_github.get_priority_issues.return_value = []
    mock_mcp.ask.return_value = "NOT VALID JSON {{{}"

    workflow = IncidentTriageWorkflow(mcp=mock_mcp, config=mock_config)
    result = workflow.execute(service_name="payments")

    assert isinstance(result, dict)
    assert result["escalate"] is True
    assert result["service"] == "payments"
