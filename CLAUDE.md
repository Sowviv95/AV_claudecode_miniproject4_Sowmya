# CLAUDE.md — FinTrack MCP Engineering Intelligence Platform

## System Purpose

FinTrack MCP Engineering Intelligence Platform is an automated operations tool for the FinTrack engineering team. It connects to GitHub and PostgreSQL via MCP (Model Context Protocol) servers and uses Claude to synthesize data from pull requests, issues, error rates, and recent commits into actionable intelligence reports. The platform supports two core workflows: a daily Morning Intelligence Brief summarizing open PRs, priority issues, and overnight database alerts, and an Incident Triage workflow that diagnoses live service incidents by correlating error rate spikes with recent deployments and known bugs.

## MCP Server Registry

| Server      | URL                              | Access        | Owner            |
|-------------|----------------------------------|---------------|------------------|
| github-mcp  | https://api.github.com/mcp/sse   | read (issues, PRs, commits) | Platform team |
| pg-mcp      | https://mcp.postgres.io/sse      | read-only     | Platform team    |

## Workflows

### WF-01: Morning Intelligence Brief
- **Trigger:** `python main.py --workflow morning-brief`
- **MCP tools:** `github_pull_requests` → `github_issues` → `pg_overnight_alerts` (via db_tools)
- **Output:** Markdown string with four sections: `## PRs_NEEDING_REVIEW`, `## OPEN_P0_P1`, `## OVERNIGHT_DB_ALERTS`, `## ACTION_ITEMS` (exactly 3 bullet points)

### WF-02: Incident Triage
- **Trigger:** `python main.py --workflow incident-triage --service <name>`
- **MCP tools:** `get_error_rate(30min)` → `github_commits` → `github_issues` → `get_error_rate(5min)`
- **Output:** JSON object with schema: `{ service, error_rate_now, error_rate_30min_avg, likely_cause, recent_deploys, recommended_action, escalate }`

## Architecture Rules

1. All tokens via environment variables only — NEVER hardcode credentials
2. Every MCP tool call must be logged via audit.log()
3. No PII flows through any prompt — use aggregated data only
4. All MCP tool wrappers must return empty lists on error — never raise exceptions to the caller
5. Claude responses must be validated before use — malformed JSON triggers a fallback with escalate=true

## Prompt Templates

### morning_brief.txt
```
You are the FinTrack Engineering Intelligence system. Your job is to produce a concise morning brief for the engineering team.

You will receive three data inputs below. Use them to produce a markdown report with EXACTLY these four section headers, in this exact order:

## PRs_NEEDING_REVIEW
## OPEN_P0_P1
## OVERNIGHT_DB_ALERTS
## ACTION_ITEMS

Rules:
- If a data source returned an empty list, you MUST still include its section header followed by: "No data returned from [source_name]" where source_name is one of: github_pull_requests, github_issues, pg_overnight_alerts
- The ACTION_ITEMS section must contain EXACTLY 3 bullet points (lines starting with "- "), prioritized most urgent first. Derive them from the data provided.
- Do NOT include any PII, raw SQL, or customer names.
- Do NOT add any sections beyond the four listed above.
- Do NOT wrap the output in a code fence.

--- DATA INPUTS ---

### Open PRs needing review:
{{PR_DATA}}

### Open P0/P1 issues:
{{ISSUE_DATA}}

### Overnight database alerts:
{{DB_ALERTS}}

--- END DATA INPUTS ---

Now produce the morning brief following the rules above exactly.
```

### incident_triage.txt
```
You are the FinTrack Incident Triage system. You are investigating a live incident for the {{SERVICE_NAME}} service.

Analyze the data below and return ONLY a JSON object matching this exact schema:

{
  "service": str,
  "error_rate_now": float,
  "error_rate_30min_avg": float,
  "likely_cause": str,
  "recent_deploys": list of strings in "sha: message" format,
  "recommended_action": str,
  "escalate": bool
}

Rules:
- "service" must be "{{SERVICE_NAME}}"
- "error_rate_now" is the error_rate from the 5-minute window data
- "error_rate_30min_avg" is the error_rate from the 30-minute window data
- "likely_cause" is your 1-2 sentence inference based on all data
- "recent_deploys" lists each recent commit as "sha_short: message"
- "recommended_action" is one specific next step
- Set "escalate" to true if error_rate_now > 3x error_rate_30min_avg, or if data is insufficient to determine root cause
- Return ONLY the JSON object. No preamble, no explanation, no markdown.
- Do NOT include any PII, raw SQL, or customer names.

--- DATA INPUTS ---

### Error rate (30-minute average):
{{ERROR_RATE_30MIN}}

### Error rate (current, last 5 minutes):
{{ERROR_RATE_NOW}}

### Recent commits touching services/{{SERVICE_NAME}}/:
{{RECENT_COMMITS}}

### Open bug issues for {{SERVICE_NAME}}:
{{OPEN_BUGS}}

--- END DATA INPUTS ---
```
