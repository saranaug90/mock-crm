# mock-crm

A mock enterprise CRM (customers, support tickets, and orders) exposed to AI
agents through governed interfaces: a validated REST API, an LLM assistant that
uses the API as tools, and an MCP server that offers the same tools to any
MCP-compatible AI app, including Claude Desktop. The CRM and the LLMs sit
behind a Kong gateway that checks every caller.

## Demo

A short walkthrough: Claude Desktop answering questions through the MCP
server, asking for approval before a change, and the CRM refusing a change
that breaks a business rule.


https://github.com/user-attachments/assets/3a12367c-4407-48b0-ae74-9b5b5977ccfd


## Why this exists

Connecting AI agents to enterprise systems is an integration problem: agents
need well-described operations, safe failure modes, and controls on what they
may change. This project builds that path in stages, on a small CRM:

1. A typed, validated data layer and an HTTP API over it.
2. An LLM triage pipeline that turns free-text customer messages into
   prioritized tickets through the API.
3. A CRM assistant that answers questions and makes changes by calling the API
   as tools, with human approval for every write.
4. An MCP server that publishes the CRM's tools in a standard protocol, so any
   MCP client can use them: Claude Desktop, or the assistant itself.
5. Security and gateways: API keys and OAuth2 tokens on the API, an agent that
   acts with the user's own permissions, and Kong in front of both the CRM and
   the LLMs.

## Architecture

```mermaid
flowchart LR
    subgraph Clients
        MC["MCP clients<br/>(Claude Desktop,<br/>assistant over MCP)"]
        AS["CRM assistant<br/>(agent loop)"]
        TP["Triage pipeline"]
    end
    MC -- "MCP over stdio" --> MS["MCP server"]
    MS -- HTTP --> API["CRM REST API<br/>(FastAPI)"]
    AS -- HTTP --> API
    TP -- HTTP --> API
    API --> SV["Services and<br/>validated data"]
```

**One entry point.** Every client, including the MCP server, reaches the CRM
through the same REST API. Validation and business rules live behind that API,
so they apply equally to every caller, and adding controls at the API
(authentication, rate limits, an API gateway) covers every AI client at once.
Version 0.4 adds exactly those controls: see
[Security and gateways](#security-and-gateways-v04).

## Features

- Pydantic models with field constraints, normalization, and cross-field rules
  (for example, a closed ticket must have an assignee)
- Strict validation: unknown fields are rejected, not silently dropped
- Readable validation error messages, suitable for feeding back to an LLM
- End-to-end API tests with isolated test data
- REST API with correct status codes (201, 404, 422) and documented error responses
- Business rules re-validated on every update; invalid changes never reach stored data
- CRM assistant with human approval for every write, a read-only mode, and an audit log
- MCP server exposing the CRM as tools, with input schemas, behaviour
  annotations, and errors the model can act on; the write tool exists only
  when writes are explicitly enabled
- Connected to Claude Desktop, and to a command-line assistant that discovers
  its tools from the MCP server and asks for approval before any change
- API keys (read and write roles) and OAuth2 bearer tokens (JWT, scopes) on every endpoint
- An agent that acts on behalf of the user, with the user's own token, and an
  audit trail of who changed what
- Kong gateway in front of the CRM (key-auth, rate limiting) and in front of
  Claude (model routing, prompt guardrails); the Anthropic key lives only in Kong
- Fully type-checked (mypy), linted (ruff), and tested (pytest), including the
  agent loop and the MCP server, with fakes in place of the model and the CRM

## Project structure

```
src/mock_crm/
├── models.py         # Pydantic models: Customer, Ticket, Order, LineItem
├── data.py           # Sample records (stand-in for a database)
├── services.py       # Query functions
├── errors.py         # Validation error formatting
├── api.py            # FastAPI service: HTTP endpoints, API keys and tokens, audit log
├── crm_auth.py       # Headers for calling the CRM: user token or API key
├── crm_tokens.py     # Bearer tokens: issue (demo) and check
├── mcp_server.py     # MCP server: the CRM's tools for any MCP client
└── agent/            # CRM assistant
    ├── tools.py      # Tool inputs, CRM calls, and the tool registry
    ├── loop.py       # Agent loop: approvals, read-only mode, audit log
    ├── chat.py       # Command-line chat
    └── mcp_agent.py  # The assistant over MCP: tools from the MCP server
tests/                # pytest suite
├── test_models.py      # Pydantic models
├── test_services.py    # Query functions
├── test_api.py         # FastAPI service, keys, tokens and the audit log
├── test_crm_auth.py    # Which credential the clients send
├── test_agent.py       # Agent loop and safety rules, with a fake model and a fake CRM
└── test_mcp_server.py  # MCP server, through an in-process MCP client and a fake CRM
scripts/
├── call_api.py       # Example client calls using httpx
├── triage_inbox.py   # LLM triage pipeline: messages → tickets via the API
├── llm_day4.py       # Triage step used by the pipeline
├── llm_day5.py       # Concurrent triage used by the pipeline
├── eval_tools.py     # Tool-choice eval against the real model
├── render_kong.py    # Builds kong/kong.yml from the template and .env
├── issue_token.py    # Demo authorization server: prints a signed token
└── ask_gateway.py    # Asks a model through Kong, with no provider key
kong/
└── kong.template.yml # Kong config with placeholders (kong.yml is generated, git-ignored)
Dockerfile            # The CRM as a container image
docker-compose.yml    # The CRM and Kong together
SECURITY.md           # The security design and its known limits
learning/             # Learning exercises: first API calls, prompting, tool use
```

## Running it

Requires [uv](https://docs.astral.sh/uv/).

```
uv sync            # install dependencies
uv run mock-crm    # run the demo
uv run pytest      # run the tests
```

## Running the API

Every endpoint needs a credential, so the API reads its keys from a git-ignored
`.env` file: `CRM_READ_KEY`, `CRM_WRITE_KEY` and `CRM_TOKEN_SECRET`. Without them
it answers 503.

```
uv run --env-file .env fastapi dev src/mock_crm/api.py
```

Then open http://127.0.0.1:8000/docs for interactive documentation, and use
**Authorize** to enter a key or a token.

For agent and MCP sessions, use `uv run --env-file .env fastapi run src/mock_crm/api.py --host 127.0.0.1`
instead: `dev` mode reloads on file changes, which resets the in-memory data, and
`--host 127.0.0.1` keeps the API reachable only from this computer. To run it
behind Kong instead, see [Security and gateways](#security-and-gateways-v04).

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Service health check |
| GET | `/tickets?status=open&min_priority=4` | Search ticket IDs by status and priority |
| GET | `/tickets/{ticket_id}` | Fetch one ticket (404 if missing) |
| POST | `/tickets` | Open a ticket for an existing customer (201); write access only |
| PATCH | `/tickets/{ticket_id}` | Update status and/or assignee; business rules re-validated (422 on violation); write access only |
| GET | `/customers/{customer_id}` | Fetch one customer (404 if missing) |
| GET | `/customers/{customer_id}/summary` | Ticket statistics for a customer |
| GET | `/customers/{customer_id}/orders` | A customer's orders |
| GET | `/customers/{customer_id}/total` | A customer's total spend |

Data is held in memory and resets when the service restarts.

## LLM triage pipeline

`scripts/triage_inbox.py` turns free-text customer messages into prioritized
tickets in the CRM:

1. **Health check:** confirms the CRM API is reachable before doing anything,
   so no LLM calls are spent when the CRM is down.
2. **Triage:** each message is sent to Claude, which returns structured output
   validated by Pydantic: queue, priority (1–5), a one-sentence summary, and a
   `needs_human` flag. Calls run concurrently, at most four at a time.
3. **Business rules in code:** priority 4–5 always requires human review,
   regardless of what the model returned.
4. **Ticket creation:** each triaged message becomes a ticket via `POST /tickets`.
   Messages triaged as `other` (not support requests) are ignored.
5. **Report:** counts of tickets created, failures, and ignored messages, a
   breakdown by queue, and the tickets that need human review.

Failures are isolated: a failed LLM call or a rejected API call is logged and
skipped, and the rest of the batch continues.

**Current limitation:** the API stores only customer and priority. Queue,
summary, and `needs_human` appear in the report but are not yet persisted.

Requires an Anthropic API key and a CRM write key in `.env`
(`ANTHROPIC_API_KEY=...`, `CRM_API_KEY=...`) and the API running:
Through Kong, the 5-requests-per-minute rate limit refuses part of a batch (429); 
run the CRM directly 
(`uv run --env-file .env fastapi run src/mock_crm/api.py --host 127.0.0.1`, 
with Compose stopped), or raise the limit.

```
uv run python scripts/triage_inbox.py
```

## CRM assistant

`src/mock_crm/agent/` is a command-line assistant for support staff: ask about
tickets and customers in plain English, or ask for changes, and it answers by
calling the CRM's API as tools.

```
You: Does C-1 have any high-priority open tickets?
[round 1] ->search_tickets {'status': 'open', 'min_priority': 4}
[round 2] ->get_ticket {'ticket_id': 'T-3'}
Assistant: Yes. C-1 has one high-priority open ticket: T-3 (priority 5, urgent). It's currently unassigned.
```

How it works:

1. The question and the list of tools (each with a description and an input
   schema generated from a Pydantic model) are sent to Claude.
2. Claude chooses which tools to call and with what arguments.
3. The code validates the arguments, calls the CRM API, and sends the results
   back to Claude.
4. This repeats until Claude answers, with a limit on the number of steps.

Every write is shown to the user and runs only if they approve it, and a
read-only mode stops write tools from being offered at all. The full list of
controls is under [Governance and security](#governance-and-security).

**Testing**

- **pytest** with a fake model and a fake CRM checks the safety rules and the
  agent loop: no API key, no server, about three seconds.
- **An eval** (`scripts/eval_tools.py`) asks the real model a set of questions
  and measures how often it chooses the right tool.

**Running it**

Requires `ANTHROPIC_API_KEY` and `CRM_API_KEY` in `.env` and the API running in `run` mode:

```
uv run --env-file .env fastapi run src/mock_crm/api.py --host 127.0.0.1
uv run python -m mock_crm.agent.chat
```

## MCP server

`src/mock_crm/mcp_server.py` publishes the CRM's tools over the
[Model Context Protocol](https://modelcontextprotocol.io), so any MCP client
can discover them (`tools/list`) and call them (`tools/call`) without custom
integration code. The server calls the same REST API as every other client
and reuses the assistant's CRM calls, so the business rules are not duplicated.

| Tool | Does | Annotations |
|---|---|---|
| `get_ticket` | Fetch one ticket by ID | read-only, idempotent |
| `search_tickets` | Find ticket IDs by status and minimum priority | read-only, idempotent |
| `get_customer` | Fetch one customer by ID | read-only, idempotent |
| `update_ticket` | Change a ticket's status and/or assignee (only with `CRM_ALLOW_WRITES=1`) | destructive, idempotent |

**How it behaves**

- **Writes off by default:** `update_ticket` is registered only when the
  environment variable `CRM_ALLOW_WRITES` is exactly `1`. Otherwise the tool
  doesn't exist, so a model can't call it. The server logs which mode it
  started in.

- **Input schemas from type hints:** each parameter's type, allowed values, and
  description become the tool's JSON schema, so the model sees, for example,
  that a ticket ID looks like `T-1` and a priority is 1–5.
- **Validation before any HTTP call:** a malformed ID is rejected by the server
  and never reaches the CRM.
- **Errors the model can act on:** a CRM 404 comes back as a tool error with the
  CRM's message; an unreachable CRM gets a clear "do not retry" message; an
  unexpected failure is logged with its traceback, and the model receives only
  a safe, generic message.
- **Safe for stdio:** logs go to stderr, so they never corrupt the protocol
  messages on stdout.
- **Credentials:** the server sends the user's token from `CRM_USER_TOKEN` if it
  is set, otherwise the API key from `CRM_API_KEY`.

**Testing:** pytest drives the server through an in-process MCP client, with a
fake CRM, covering tool discovery, success, not-found, invalid input, an
unreachable CRM, and both modes: the write tool hidden when writes are off,
and sending only the requested change when they're on. The server is built by
`build_server(allow_writes=...)`, so one test run checks both.

**Running it**

With the API running (as above), any MCP client can start the server as a
child process over stdio with this command:

```
uv run python -m mock_crm.mcp_server
```

The CRM's address comes from the `CRM_URL` environment variable
(default `http://127.0.0.1:8000`, which is Kong when the gateway is running).

**Connecting Claude Desktop:** add the server to `claude_desktop_config.json`
(Settings → Desktop app → Developer → Edit Config), at the top level of the file,
then quit Claude Desktop fully and start it again:

```json
"mcpServers": {
  "mock-crm": {
    "command": "C:\\path\\to\\mock-crm\\.venv\\Scripts\\python.exe",
    "args": ["-m", "mock_crm.mcp_server"],
    "env": { "CRM_API_KEY": "<the CRM read key>" }
  }
}
```

Claude Desktop passes the server only a few safe environment variables plus
this `env`, so the key must be listed here. Add `"CRM_ALLOW_WRITES": "1"` (and a
write key) to enable the write tool. Claude Desktop then asks for approval
before each change. The server's log (including the mode it started in) is in
Claude Desktop's logs folder, as `mcp-server-mock-crm.log`.

### The assistant over MCP

`src/mock_crm/agent/mcp_agent.py` is the CRM assistant rebuilt as an MCP
client. It contains no CRM code: it starts the MCP server, discovers the tools
with `list_tools`, and runs them with `call_tool`. Adding a tool to the server
needs no change to the assistant.

Approval is decided from each tool's annotations: a tool runs without asking
only if the server marks it read-only. Anything else, including a tool with no
annotations, is treated as a write and shown to the user for approval first.

```
uv run python -m mock_crm.agent.mcp_agent          # read-only
$env:CRM_ALLOW_WRITES = "1"                          # PowerShell: enable writes
uv run python -m mock_crm.agent.mcp_agent          # asks before each change
```

To act on behalf of a user, set `CRM_USER_TOKEN` to that user's token: the
assistant passes it to the MCP server, which sends it to the CRM, so the
assistant can never do more than the user may.

### What testing with a real model showed

- **The approval prompt caught an unrequested change.** Asked only to assign a
  ticket, the model also tried to close it, carrying over an earlier request.
  The approval prompt showed the arguments, and the change was declined. Tool
  descriptions guide a model; they don't control it.
- **Business rules hold even after approval.** An approved request to close an
  unassigned ticket was refused by the CRM (422). The model received the CRM's
  reason as a tool error, explained it, and suggested assigning the ticket first.
- **A tool-design gap.** Asked for a customer's open tickets, the model fetched
  only some of them, because ticket search returns IDs without customers. No
  code failed; the fix is a better tool (a customer filter), which is on the
  roadmap.
- **Permissions hold even after approval.** With writes on and the change
  approved, a read-only user's request was refused by the CRM (403); the model
  explained that the account could only read.

## Security and gateways (v0.4)

The CRM now sits behind a **Kong gateway** (open source, 3.9, DB-less), and Kong also acts as an **AI gateway** in front of Claude. Every request is checked twice: Kong asks *is this a known caller?*, the CRM asks *may this caller do this?* See [SECURITY.md](SECURITY.md) for the full design and its known limits.

```mermaid
flowchart LR
    client["Client / agent"] -->|X-API-Key| kong["Kong gateway"]
    kong -->|"key-auth, rate limit"| crm["CRM API (no published port)"]
    kong -->|"key-auth, prompt guard, ai-proxy"| llm["Claude Haiku / Sonnet"]
    desktop["Claude Desktop"] -->|stdio| mcp["MCP server"]
    mcp -->|"API key or user's bearer token"| crm
```

What this milestone adds:

- **API keys** in FastAPI: a read key and a write key; 401 for unknown callers, 403 for a read-only write, 503 when no keys are configured (fail closed).
- **OAuth2 bearer tokens (JWT)**: the token's `scope` decides read or write; signature, expiry and audience are checked before any claim is trusted.
- **Agent on behalf of a user**: the MCP agent forwards the user's own token, so a read-only user's write is refused by the CRM even when writes are on and approved.
- **Audit trail**: the CRM logs who made each change (`Ticket T-2 updated by saranya`).
- **Docker and Compose**: the CRM runs in a container with no published port; Kong is the only way in. Keys are passed at run time, never built into the image.
- **Kong**: `key-auth` with `reader` and `writer` consumers, and a rate limit (5 requests per minute).
- **AI gateway**: `/llm/fast` (Haiku) and `/llm/smart` (Sonnet) through Kong's `ai-proxy`; only Kong holds the Anthropic key; `ai-prompt-guard` blocks injection phrases, requests for secrets and card numbers before they reach the model.

### Proof: the gateway stops callers before the CRM

The same five requests, as seen by each layer:

| Request | Kong logged | CRM logged |
|---|---|---|
| no key | 401 | — |
| wrong key | 401 | — |
| read key, GET | 200 | 200 |
| read key, PATCH | 403 | 403 |
| write key, PATCH | 200 | 200 |

Kong rejected the two unknown callers itself; the CRM saw only the three requests that passed Kong, and still refused the read-only write.

### Run it

```powershell
# .env holds CRM_READ_KEY, CRM_WRITE_KEY, CRM_TOKEN_SECRET and ANTHROPIC_API_KEY (never committed)
uv run python scripts/render_kong.py      # writes kong/kong.yml (git-ignored) from the template
docker compose up --build -d              # the CRM and Kong; Kong on http://127.0.0.1:8000

# Ask a model through the gateway, with no Anthropic key in this program
$env:GATEWAY_KEY = "<a Kong consumer key>"
uv run python scripts/ask_gateway.py triage "Customer says: my invoice is wrong. Priority 1-5?"
```

## Governance and security

The controls are layered, so no single layer has to be trusted on its own.
Details and known limits are in [SECURITY.md](SECURITY.md).

| Layer | Control | Status |
|---|---|---|
| Data and API | Pydantic validation; business rules re-checked on every update | Done |
| Tool inputs | Arguments validated against the tool's schema before the CRM is called | Done |
| Tool offering | Write tools offered only when writes are enabled (least privilege); off by default | Done (assistant, MCP server) |
| Approval | Every write shown to a person and run only if approved; tools not marked read-only count as writes | Done (assistant, assistant over MCP, Claude Desktop) |
| Errors | Internal details stay in logs; the model gets safe, actionable messages | Done |
| Audit | Every tool call recorded with its arguments and whether it was approved; the CRM logs who made each change | Done (assistant, CRM); assistant over MCP prints only |
| Prompt injection | Tool results treated as data, never as instructions; tested | Done (assistant) |
| Identity | API keys with read and write roles; OAuth2 bearer tokens with scopes; the agent forwards the user's own token | Done |
| Gateway | Kong in front of the CRM: key-auth, rate limiting, logging; the CRM has no other way in | Done |
| AI gateway | Kong in front of the LLMs: model routing, the provider key only in Kong, prompt guardrails | Done |

## Design notes

- **Layered design:** `services.py` holds the data logic with no knowledge of
  HTTP; `api.py` translates its results into HTTP status codes. The same
  services back every interface unchanged.
- **Separate input models:** `TicketCreate` and `TicketUpdate` define what a
  caller may send. The server owns the ticket ID and initial status, and
  unknown fields are rejected.
- **Validate before saving:** a PATCH merges the changes onto the current
  ticket and re-validates the whole record before storing it, so an update
  can never produce a ticket that breaks a business rule.
- **Missing vs. empty:** an unknown customer returns 404, while a known
  customer with no orders returns an empty list.
- **The MCP server calls the API, not the services:** keeping one entry point
  means validation, business rules, and gateway policies apply to AI
  clients exactly as they do to any other caller.
- **Deny by default:** writes are enabled only by an exact setting
  (`CRM_ALLOW_WRITES=1`), and an unlabelled tool is treated as a write. A
  missing or mistyped setting fails safe.
- **One server, any client:** the same MCP server, unchanged, serves Claude
  Desktop and the assistant over MCP.
- **A role, not a key:** `caller_role` turns either credential into a role, so
  `require_write` works unchanged for API keys and tokens.
- **The data owner enforces:** approvals and write switches live in the agent;
  the permission check that must not be bypassed lives in the CRM.

## Roadmap

- [x] Typed, validated data layer
- [x] Async FastAPI service exposing the CRM
- [x] LLM triage pipeline: free-text messages become prioritized tickets via the API
- [x] LLM tool calling against the service, with approvals, read-only mode, and an audit log
- [x] MCP server wrapping the CRM (read tools)
- [x] MCP write tool, off unless explicitly enabled
- [x] Connect the MCP server to a desktop AI app, with a recorded demo
- [x] The assistant as an MCP client, with approval decided by tool annotations
- [x] Authentication (API keys, then OAuth2) and an API gateway in front of the CRM
- [x] An agent acting on behalf of the user, and an audit trail of changes
- [x] An AI gateway: model routing and prompt guardrails
- [ ] A customer filter for ticket search (a gap found in testing)
- [ ] An audit file for the assistant over MCP
- [ ] The same agent running on AWS Bedrock