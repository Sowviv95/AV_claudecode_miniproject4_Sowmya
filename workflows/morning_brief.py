"""
Morning Intelligence Brief Workflow (WF-01) — TASK 3: Complete this file.

This workflow runs every morning and gives the FinTrack engineering team
a concise, data-driven overview of what needs attention.

Data sources:
  - GitHub: open PRs needing review, open P0/P1 issues
  - PostgreSQL: services with elevated error rates overnight

Output: A markdown string with 4 required sections (see task description).
"""
from __future__ import annotations
import json
import time

from mcp import github_tools, db_tools
from workflows.base import BaseWorkflow


class MorningBriefWorkflow(BaseWorkflow):
    name = "morning_brief"

    def execute(self) -> str:
        """
        TASK 3: Implement this method.

        Steps:
          1. Call github_tools.get_open_prs(self.mcp, self.config.GITHUB_REPO)
          2. Call github_tools.get_priority_issues(self.mcp, self.config.GITHUB_REPO)
          3. Call db_tools.get_overnight_alerts()
          4. Load the prompt template with self._load_prompt("morning_brief.txt")
          5. Inject the data into the prompt (replace placeholders or format inline)
          6. Call self.mcp.ask(prompt) to get Claude's formatted response
          7. Return the response string

        The returned string must contain these exact section headers:
            ## PRs_NEEDING_REVIEW
            ## OPEN_P0_P1
            ## OVERNIGHT_DB_ALERTS
            ## ACTION_ITEMS

        If a data source returns an empty list, include the section header with:
            "No data returned from [source_name]"

        Returns:
            str: The formatted markdown brief.
        """
        repo = self.config.GITHUB_REPO

        prs = github_tools.get_open_prs(self.mcp, repo)
        issues = github_tools.get_priority_issues(self.mcp, repo)
        alerts = db_tools.get_overnight_alerts()

        pr_text = json.dumps(prs, indent=2) if prs else "[]"
        issue_text = json.dumps(issues, indent=2) if issues else "[]"
        alert_text = json.dumps(alerts, indent=2) if alerts else "[]"

        prompt = self._load_prompt("morning_brief.txt")
        prompt = prompt.replace("{{PR_DATA}}", pr_text)
        prompt = prompt.replace("{{ISSUE_DATA}}", issue_text)
        prompt = prompt.replace("{{DB_ALERTS}}", alert_text)

        response = self.mcp.ask(prompt)
        return response
