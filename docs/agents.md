# Coding agents

llmtap works with any agent that lets you point it at a base URL. The general recipe:

```bash
llmtap keys add anthropic              # optional: the agent gets a placeholder, never the real key
llmtap wrap --max-call-usd 1 --budget-daily 10 -- <agent command>
```

`wrap` starts the proxy, sets `ANTHROPIC_BASE_URL`, `OPENAI_BASE_URL` and `OPENAI_API_BASE`, puts placeholders in
the API key variables of providers you've stored a key for, and runs the command. Afterwards:

```bash
llmtap xray          # what the agent sent: system prompt, tools, history, and why the cache missed
llmtap whatif        # what the same session would have cost on other models
llmtap report --open # a shareable HTML report
```

> **Status:** the setups below follow each agent's own documentation. They have not all been tested end to end yet.
> If you try one, please tell us how it went in an issue.

## Claude Code

Claude Code reads `ANTHROPIC_BASE_URL`, so `wrap` is enough when you use an API key:

```bash
llmtap wrap -- claude
```

With a Claude subscription login (instead of an API key), traffic may not use the base URL in the same way; this
hasn't been verified.

**Import Claude Code's own logs**: Claude Code keeps a JSONL log per session under `~/.claude/projects` (or
`$CLAUDE_CONFIG_DIR/projects`), with each call's model and token usage. `llmtap import` reads them, so you get spend
and cache numbers for any session, wrapped or not, on an API key or a Pro/Max login:

```bash
llmtap import --dry-run          # what it found, without writing anything
llmtap import                    # store it; safe to re-run, rows are updated, not duplicated
llmtap stats --by tag:session    # then the usual commands work
```

What you get:

- **Cost**: each call priced at API list price. On Pro/Max that isn't what you pay; it's what the same usage is
  worth on the API. Totals can come out a little under Claude Code's own, because some of its small background
  calls aren't written to the transcript.
- **Cache rebuilds**: calls that wrote the whole prompt to the cache again instead of reading it, with a cause the
  logs can show: an idle gap longer than the cache TTL (5 minutes, or 1 hour), a model switch, a compaction, or
  "prefix changed" when none of those fits.
- **Tags** on every row: `session`, `cwd`, `branch`, `subagent`, and `import=claude-code`.

What you don't get: the logs keep the conversation, not the exact request bodies, so `llmtap xray` can't diff two
imported calls to say *what* changed in the prefix. Run through `llmtap wrap -- claude` (API key) for that. Calls the
proxy already recorded are skipped when you import, so doing both doesn't count anything twice, and imported calls
don't count toward `--budget-daily`.

**Status line**: show today's spend, cache hit rate and the last request's size at the bottom of Claude Code:

```bash
llmtap statusline --setup      # prints the snippet for ~/.claude/settings.json
```

```json
{ "statusLine": { "type": "command", "command": "llmtap statusline" } }
```

**Prompt caching on autopilot**: Claude Code already sets its own cache breakpoints, so `--auto-cache` leaves it
alone. It helps your own Anthropic scripts and agents that send none: `llmtap wrap --auto-cache -- python agent.py`.

**MCP server**: let Claude Code ask llmtap what it has been spending and why a call missed the cache:

```bash
claude mcp add llmtap -- llmtap mcp
```

It's read-only and local: `spend_summary`, `recent_requests`, `explain_request` and `optimize` read llmtap's
database over stdio. `llmtap optimize` prints the same savings report in your terminal.

Claude Code's built-in web search runs on Anthropic's servers. If you use a stored key, allow it explicitly:
`llmtap keys limit anthropic --allow-server-tools` ([why](what-may-leave.md#provider-side-tools)).

## Codex CLI

Codex takes its endpoint from `~/.codex/config.toml` rather than `OPENAI_BASE_URL`. Add a provider that points at
llmtap (run `llmtap serve` in another terminal, or use the port `wrap` prints):

```toml
model_provider = "llmtap"

[model_providers.llmtap]
name = "llmtap"
base_url = "http://127.0.0.1:4141/v1"
env_key = "OPENAI_API_KEY"
wire_api = "responses"
```

Then run `codex` with `OPENAI_API_KEY` set to your key or to `llmtap-key-openai`. Signing in with a ChatGPT account
instead of an API key sends traffic elsewhere, so llmtap won't see it.

## Aider

Aider talks to OpenAI-compatible APIs through `OPENAI_API_BASE`, which `wrap` sets:

```bash
llmtap wrap -- aider --model gpt-5
```

For other providers, pass Aider's own base-URL option for that provider and point it at llmtap
(`http://127.0.0.1:<port>/<provider>/...`, see [integrations.md](integrations.md)).

## Anything else

If the tool has a "base URL", "API base" or "endpoint" setting, point it at `http://127.0.0.1:4141` (Anthropic
style) or `http://127.0.0.1:4141/v1` (OpenAI style), or `http://127.0.0.1:4141/<provider>/...` for the other built-in
providers. Tools that call the model from their own servers (Cursor, for example) can't be seen by a local proxy.

## Recommended limits for agents

| Flag | Why |
|---|---|
| `--max-call-usd 1` | Refuses one giant call (a whole repository in the context) before it's sent |
| `--budget-daily 10` | A hard daily cap, with warnings at 50 / 80 / 95% |
| `--loop-threshold 5` | Stops an agent sending the same request over and over |
| `--keys-only` | Refuses any real API key, only placeholders get through ([why](what-may-leave.md#real-keys-and-keys-only-mode)) |

To stop an agent sending data anywhere except through llmtap, run it in a box: [sandbox.md](sandbox.md).
