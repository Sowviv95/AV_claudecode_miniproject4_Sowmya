# Mini Project — Understanding Questions

---

## Q1 — MCP tool call vs regular API call

In a regular API call, your application code directly sends HTTP requests to an external service (e.g., GitHub REST API) and handles authentication, pagination, and response parsing itself. With an MCP tool call, as seen in `mcp/client.py`, the application sends a prompt to Claude with MCP servers attached, and Claude decides how to invoke the tool — the Anthropic SDK brokers the connection to the external service on your behalf. This means the application never makes direct HTTP calls to GitHub or PostgreSQL; instead, it delegates through Claude's `beta.messages.create()` with the `mcp_servers` parameter, and the MCP protocol handles authentication and data retrieval transparently.

## Q2 — Tool call JSON structure sketch

```json
{
  "model": "claude-sonnet-4-20250514",
  "max_tokens": 4096,
  "messages": [
    {
      "role": "user",
      "content": "Call the github_issues tool with these exact parameters: {\"repo\": \"owner/repo\", \"state\": \"open\"}. Return only the tool result as-is."
    }
  ],
  "mcp_servers": [
    {
      "type": "url",
      "url": "https://api.github.com/mcp/sse",
      "name": "github-mcp",
      "authorization_token": "<GITHUB_TOKEN>"
    }
  ],
  "betas": ["mcp-client-2025-04-04"]
}
```

This mirrors the structure in `MCPClient.call()` at `mcp/client.py:82-88`. The prompt instructs Claude to call a specific tool with exact parameters, and the `mcp_servers` list tells the SDK which MCP endpoints are available for Claude to use.

## Q3 — Why read-only PAT?

The GitHub PAT is configured with read-only scopes (Issues, PRs, Contents, Metadata) as noted in `.env.example` because this platform only needs to query data — it never creates, modifies, or deletes resources on GitHub. Using a read-only token follows the principle of least privilege: if the token is compromised or the AI produces unexpected behavior, the blast radius is limited to data exfiltration rather than repository modification. This is especially important since the token is passed to an MCP server where Claude has some autonomy over which tool calls to make.

## Q4 — BaseWorkflow.run() pattern

The `BaseWorkflow.run()` method in `workflows/base.py` implements the Template Method pattern. It wraps the subclass's `execute()` call with consistent timing (`time.perf_counter()`), status logging via Rich console, and exception handling that prints the error with elapsed time before re-raising. This means every workflow automatically gets performance measurement and error reporting without duplicating that boilerplate — subclasses like `MorningBriefWorkflow` and `IncidentTriageWorkflow` only need to implement `execute()` with their specific logic.

## Q5 — AuditLogger fields and input_hash

The AuditLogger records six fields per entry: `timestamp` (ISO 8601 UTC), `workflow` (which workflow made the call), `tool` (MCP tool name), `input_hash` (SHA-256 of the tool input), `status` (success/error), and `duration_ms` (wall-clock time). The `input_hash` field uses SHA-256 of the JSON-serialized input with sorted keys instead of storing raw input because the input may contain sensitive data like API tokens or repository details. Hashing provides a deterministic fingerprint for correlating and deduplicating calls without exposing PII or credentials in the audit log, which aligns with the architecture rule that no PII flows through the system.

## Q6 — FINTRACK_PG_READ_URL naming

The environment variable is named `FINTRACK_PG_READ_URL` rather than just `PG_URL` for two important reasons. The `FINTRACK_` prefix namespaces it to this application, preventing collisions with other tools or services on the same machine that might also use PostgreSQL. The `READ` in the name explicitly signals that this connection string should point to a read-only database user or replica — this is both documentation-as-code and a safety guardrail reminding operators not to supply a connection string with write privileges, since the platform should never modify production data.

## Q7 — Incident triage — why two DB queries?

The incident triage workflow in `workflows/incident_triage.py` calls `get_error_rate()` twice: first with `window_minutes=30` and then with `window_minutes=5`. The 30-minute window provides a baseline average error rate, while the 5-minute window captures the current spike. Comparing these two values is essential for the escalation rule (escalate if current > 3x baseline) — without both measurements, you cannot distinguish a genuine incident from normal error variance. The 30-minute call is made first so that the time spent on subsequent GitHub queries doesn't affect the freshness of the 5-minute "current snapshot" taken just before sending data to Claude.

## Q8 — Graceful degradation pseudocode

```
function execute(service_name):
    # Each data call is wrapped in try/except — failures produce defaults, not crashes
    try:
        error_rate_30 = db_tools.get_error_rate(service_name, window=30)
    except Exception as e:
        log_warning(e)
        error_rate_30 = {}          # empty dict — prompt will show no data

    try:
        commits = github_tools.search_recent_commits(mcp, repo, service_name)
    except Exception as e:
        log_warning(e)
        commits = []                # empty list — no recent deploys

    try:
        bugs = github_tools.get_priority_issues(mcp, repo, labels=["bug", service_name])
    except Exception as e:
        log_warning(e)
        bugs = []

    try:
        error_rate_5 = db_tools.get_error_rate(service_name, window=5)
    except Exception as e:
        log_warning(e)
        error_rate_5 = {}

    # Build prompt with whatever data we have (empty values are valid)
    prompt = load_template().inject(error_rate_30, error_rate_5, commits, bugs)
    response = mcp.ask(prompt)

    # Final safety net: if Claude returns unparseable JSON, return escalation fallback
    try:
        return json.parse(response)
    except JSONError:
        log_warning("Malformed JSON from Claude: " + response)
        return { service: service_name, escalate: true, likely_cause: "parse failure" }
```

This is the actual pattern used in `workflows/incident_triage.py`. The key insight is two layers of degradation: individual data calls fail gracefully to empty defaults (so the workflow continues with partial data), and if Claude's final response is unparseable, the system returns a hardcoded fallback dict with `escalate=true` to ensure a human gets paged rather than silently dropping the incident.
