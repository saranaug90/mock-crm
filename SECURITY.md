# Security

How mock-crm protects its data, and what would change in production. mock-crm is a learning project: it runs locally, with in-memory data.

## At a glance

```mermaid
flowchart LR
    client["Client / agent"] -->|X-API-Key| kong["Kong gateway"]
    kong -->|"key-auth, rate limit"| crm["CRM API"]
    kong -->|"key-auth, prompt guard, ai-proxy"| llm["Anthropic: Haiku / Sonnet"]
    desktop["Claude Desktop"] -->|stdio| mcp["MCP server"]
    mcp -->|"API key or user's bearer token"| crm
```

Every request is checked twice: Kong asks *is this a known caller?*, and the CRM asks *may this caller do this?* (defence in depth).

## Authentication: who is calling

| Credential | Header | Checked by | Notes |
|---|---|---|---|
| API key | `X-API-Key` | Kong (`key-auth` consumers `reader`, `writer`) and the CRM (`secrets.compare_digest`) | long-lived; identifies a client, not a person |
| Bearer token (JWT) | `Authorization: Bearer <token>` | the CRM (`crm_tokens.check_token`: signature, `exp`, `aud`) | short-lived (15 min); names the user in `sub` |

- No credential, or an invalid one: **401**. Wrong-key messages are deliberately vague.
- No keys or token secret configured: **503**: the CRM fails closed.

## Authorisation: what they may do

- API keys carry a role: the read key may only read; the write key may also POST and PATCH.
- Tokens carry a scope: `tickets:read` or `tickets:write`; any other scope gets **403**.
- `require_write` turns a read-only caller's POST or PATCH into **403**, whichever credential it came from.

## Agents and MCP

- **Writes are off by default.** The MCP server offers `update_ticket` only when `CRM_ALLOW_WRITES=1`.
- **Tool annotations** mark read-only and write tools; they are labels, not locks.
- **Human approval:** the agent asks a person before every write tool call.
- **On behalf of the user:** with `CRM_USER_TOKEN` set, the agent sends the user's own token, so it can never do more than that user. A read-only user's write is refused by the CRM (403) even when writes are on and approved.
- Tool results and ticket text are treated as data, not instructions (prompt injection).

## Gateway (Kong 3.9, open source, DB-less)

- `key-auth` on every service; `rate-limiting` (5 requests per minute) on the CRM service: **429**.
- On the CRM service, `hide_credentials: false` passes the key on, so the CRM can check it again and decide read vs write. On the LLM service it is `true`, so the provider never sees internal keys.
- The CRM container publishes no port, so the only way in is through Kong. Kong's Admin API is off.
- Kong's config is rendered from `kong/kong.template.yml` (committed, placeholders only) into `kong/kong.yml` (git-ignored, holds the real keys). The render script stops if a key is missing. Otherwise the template's placeholder text (for example `${CRM_READ_KEY}`, which anyone can read on GitHub) would be left in `kong.yml`, and Kong would accept it as a real key.

## AI gateway

- Apps call `/llm/fast` (Claude Haiku) or `/llm/smart` (Claude Sonnet) with their Kong consumer key. **Only Kong holds the Anthropic key**; the consumer key is stripped before Kong calls the provider.
- `max_tokens` caps every answer (cost control).
- `ai-prompt-guard` blocks prompts that match injection phrases, requests to reveal secrets, or 16-digit card numbers (**400**) before they reach the model.

## Audit

- The CRM logs every successful change with who made it: the token's `sub`, or `api-key` (a key can't name a person).
- The Week 4 agent (`agent/loop.py`) appends one line per tool call to `audit.jsonl` (git-ignored), including whether a write was approved. The MCP agent reuses its approval prompt but only prints its tool calls; it keeps no audit file yet.

## Secrets

- All keys and secrets live in `.env`, which is git-ignored and listed in `.dockerignore`; images never contain keys (`--env-file` at run time).
- Never paste keys into chat, code, commits or logs; rotate any key that leaks.

## Known limits, and production changes

| Here | In production |
|---|---|
| HS256 tokens with a shared secret, issued by a script | RS256 tokens from an identity provider (e.g. Entra ID), verified with its JWKS |
| Two Kong consumers shared by all clients | one consumer per app, plus Kong's ACL plugin per route |
| Regex prompt guardrails (miss rephrased attacks) | meaning-based guardrails (Kong AI Semantic Prompt Guard, Enterprise) as well |
| No rate limit on the LLM routes | a rate limit per consumer, ideally by tokens rather than requests |
| Local stdio MCP server, configured per laptop | remote HTTP MCP server behind the gateway, with OAuth and a registry |
| MCP agent prints tool calls, keeps no record | the MCP agent records every tool call too (it could reuse `audit` from `agent/loop.py`) |
| Plain HTTP on localhost | HTTPS everywhere |
| Audit lines in the CRM's log | central, searchable audit store; failed attempts logged too |
| Secrets in `.env` | a secrets vault with rotation |

## Reporting a problem

Please report security issues privately through GitHub's **Report a vulnerability** (Security tab), not in a public issue.