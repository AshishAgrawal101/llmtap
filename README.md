<div align="center">

<img src="assets/logo.svg" alt="llmtap" width="360">

### The flight recorder & firewall for LLM apps and coding agents.

**One command. Zero code changes. Zero dependencies. Nothing leaves your machine.**<br>
See every LLM call and what it cost, find out why your prompt cache missed, keep real API keys away from agents,
and stop leaked secrets and runaway loops before they reach the API.

[![PyPI](https://img.shields.io/pypi/v/llmtap-proxy?color=3775A9&label=pypi)](https://pypi.org/project/llmtap-proxy/)
[![Downloads](https://img.shields.io/pypi/dm/llmtap-proxy?color=2ea44f)](https://pypistats.org/packages/llmtap-proxy)
[![CI](https://github.com/AshishAgrawal101/llmtap/actions/workflows/ci.yml/badge.svg)](https://github.com/AshishAgrawal101/llmtap/actions/workflows/ci.yml)
[![GitHub Marketplace](https://img.shields.io/badge/Marketplace-llmtap%20secret%20scan-2ea44f?logo=github)](https://github.com/marketplace/actions/llmtap-secret-scan)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Zero dependencies](https://img.shields.io/badge/dependencies-zero-2ea44f)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-ff69b4)](CONTRIBUTING.md)

[30-second start](#-30-second-start) ·
[Features](#-features) ·
[Cassettes for CI](#-recordreplay-cassettes-vcr-for-llms) ·
[Guard](#-secret-guard) ·
[What may leave](#-what-may-leave) ·
[X-ray](#-x-ray-what-your-coding-agent-sends) ·
[CLI](#-cli-cheatsheet) ·
[How it works](#-how-it-works) ·
[Comparison](#-how-does-it-compare) ·
[FAQ](#-faq)

</div>

```bash
llmtap wrap -- python my_agent.py
```

That's the whole integration. llmtap starts a local proxy, points your app's LLM SDKs at it through
environment variables, runs your command, and prints what happened when it exits: every request, every token,
every cent.

| If you… | llmtap gives you |
|---|---|
| run **Claude Code, Codex or Aider** | what each call cost, where the tokens go, why the cache missed, a hard budget, and placeholder keys instead of real ones ([setup](docs/agents.md)) |
| build an **LLM app** | a live dashboard of every request, guards for leaked secrets, and free offline replay of LLM calls in your tests |
| want to **spend less** | `llmtap optimize`: ranked ways to cut the bill with the exact fix for each, and `--auto-cache` to turn on prompt caching without touching your code |
| want to keep **secrets out of git** | `llmtap scan .` and a [GitHub Action](https://github.com/marketplace/actions/llmtap-secret-scan) that also find your own `.env` values base64- or hex-encoded |

---

## ⚡ 30-second start

```bash
uvx --from llmtap-proxy llmtap demo   # just looking? runs the demo without installing anything (needs uv)

pip install llmtap-proxy              # stdlib only, nothing else gets installed; the command is `llmtap` (pipx works too)
llmtap demo                           # fake LLM traffic + the live dashboard in your browser. No API key needed.
llmtap demo --history 5000            # ...with a busy synthetic week already in it
llmtap wrap -- python app.py          # now do it for real with your own app
```

If llmtap saves you money or a leaked key, a ⭐ [on GitHub](https://github.com/AshishAgrawal101/llmtap) helps other
people find it.

<div align="center">
  <img src="assets/demo.gif" alt="llmtap tour: the dashboard, a leaked key caught, why a coding agent's prompt cache missed, light theme" width="900">
  <br><br>
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="assets/dashboard-light.png">
    <img src="assets/dashboard.png" alt="The llmtap dashboard: spend, requests, tokens, cache savings, leaks caught, spend by model, context X-ray and the live request feed" width="900">
  </picture>
  <br><sub>The live dashboard at <code>http://127.0.0.1:4141/_llmtap/</code>. Works offline, no CDN, no account.</sub>
</div>

---

## 🤔 Why

If you build with LLMs you have probably hit at least one of these:

- **Surprise bills.** An eval loop or a forgotten `for` loop burned $80 overnight, and the provider console only tells you *tomorrow*, in aggregate.
- **Flaky, expensive LLM tests.** CI needs a real API key, every run costs money, and the model answers slightly differently each time.
- **Leaked keys in prompts.** Someone pastes a `.env` file, a stack trace or a config blob into a prompt, and your AWS key is now in a third party's logs.
- **Agents stuck in loops at 3am.** The agent retries the same tool call 400 times. Nothing stops it except your credit card limit.
- **No idea what your framework actually sends.** LangChain, LlamaIndex or an agent SDK builds a 9,000-token prompt behind your back, and you can't see it.

llmtap sits on the wire between your code and the LLM API, so it sees *exactly* what is sent and received,
no matter which language, SDK or framework produced it. It's just a base URL.

## ✨ Features

<table>
<tr>
<td width="33%" valign="top">

**🔴 Live dashboard**<br>
Every request and response, streaming included, in a local web UI. Search prompts, inspect raw bodies, watch spend tick up in real time.

</td>
<td width="33%" valign="top">

**💸 Exact cost tracking**<br>
Per-call USD cost from reported token usage (including prompt-cache reads and writes) for Claude (direct or on AWS Bedrock), GPT, o-series, Gemini, Llama, DeepSeek and more.

</td>
<td width="33%" valign="top">

**📼 Record & replay**<br>
VCR for LLMs. Record real traffic to a `.jsonl` cassette once, then replay it in CI with fake keys: deterministic, offline, $0.

</td>
</tr>
<tr>
<td valign="top">

**✂️ Spend less**<br>
`llmtap optimize` ranks every way your bill can shrink, with the fix. `--auto-cache` turns on prompt caching for you, and the dev cache makes re-runs free.

</td>
<td valign="top">

**🛡️ Secret guard**<br>
Detects API keys, tokens, private keys and JWTs (and optionally emails, phone numbers and cards) in prompts. Warn, redact or block.

</td>
<td valign="top">

**🧯 Budgets & loop breaker**<br>
Hard daily and per-session spend caps, plus automatic blocking of identical requests repeated N times in W seconds.

</td>
</tr>
<tr>
<td valign="top">

**🔌 Every provider**<br>
Anthropic, OpenAI, OpenRouter, Groq, Together, Mistral, DeepSeek, Ollama, and any OpenAI-compatible endpoint you add.

</td>
<td valign="top">

**🌍 Every language**<br>
Python, Node, Go, Rust, curl: if it lets you set a base URL, llmtap sees it. Streaming (SSE) is relayed chunk by chunk.

</td>
<td valign="top">

**📦 Zero dependencies**<br>
Pure Python 3.11+ standard library. SQLite for storage. No Docker, no signup, no telemetry. Nothing leaves your machine except the upstream call.

</td>
</tr>
</table>

---

## 🚀 Usage

### Option 1: `llmtap wrap` (recommended)

```bash
llmtap wrap -- python my_agent.py
llmtap wrap -- npm run dev
llmtap wrap --cache --guard redact -- pytest -x
```

`wrap` starts the proxy on a free port, runs your command with these variables set, propagates the exit code,
and prints a cost/usage summary when the command finishes:

| Variable | Value | Read by |
|---|---|---|
| `ANTHROPIC_BASE_URL` | `http://127.0.0.1:<port>` | Anthropic SDKs (Python, TypeScript, Go…), Claude Agent SDK, Claude Code |
| `OPENAI_BASE_URL` | `http://127.0.0.1:<port>/v1` | OpenAI SDKs (Python, Node…) and most OpenAI-compatible clients |
| `OPENAI_API_BASE` | `http://127.0.0.1:<port>/v1` | Older clients, LangChain, Aider |
| `LLMTAP_URL` | `http://127.0.0.1:<port>` | Your own code, if you want to build URLs for other upstreams |

### Option 2: run the proxy, point your app at it

```bash
llmtap serve                     # proxy + dashboard on http://127.0.0.1:4141
eval "$(llmtap env)"             # in another shell: export the base-URL variables
python my_agent.py
```

Or set the base URL yourself, per SDK:

<details open>
<summary><b>Python: <code>anthropic</code></b></summary>

```python
# Zero code changes: ANTHROPIC_BASE_URL=http://127.0.0.1:4141 python app.py
# or explicitly:
import anthropic

client = anthropic.Anthropic(base_url="http://127.0.0.1:4141")
msg = client.messages.create(
    model="claude-sonnet-5-5",
    max_tokens=512,
    messages=[{"role": "user", "content": "Explain SSE in one paragraph."}],
)
```
</details>

<details open>
<summary><b>Python: <code>openai</code></b></summary>

```python
# Zero code changes: OPENAI_BASE_URL=http://127.0.0.1:4141/v1 python app.py
# or explicitly:
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:4141/v1")
resp = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Write a haiku about proxies."}],
)
```
</details>

<details>
<summary><b>Node / TypeScript</b></summary>

```js
// Zero code changes: OPENAI_BASE_URL / ANTHROPIC_BASE_URL are read by the official SDKs.
import OpenAI from "openai";
import Anthropic from "@anthropic-ai/sdk";

const openai = new OpenAI({ baseURL: "http://127.0.0.1:4141/v1" });
const anthropic = new Anthropic({ baseURL: "http://127.0.0.1:4141" });
```
</details>

<details>
<summary><b>curl</b></summary>

```bash
# Anthropic
curl http://127.0.0.1:4141/v1/messages \
  -H "x-api-key: $ANTHROPIC_API_KEY" -H "anthropic-version: 2023-06-01" \
  -H "content-type: application/json" \
  -d '{"model":"claude-haiku-4-5","max_tokens":128,"messages":[{"role":"user","content":"hi"}]}'

# OpenAI
curl http://127.0.0.1:4141/v1/chat/completions \
  -H "authorization: Bearer $OPENAI_API_KEY" -H "content-type: application/json" \
  -d '{"model":"gpt-4o-mini","messages":[{"role":"user","content":"hi"}]}'
```
</details>

More: Go, LangChain, LlamaIndex, Vercel AI SDK, Claude Agent SDK, LiteLLM, DSPy, Aider, Ollama… in
**[docs/integrations.md](docs/integrations.md)**.

### Other providers: the `/<name>/` prefix

Any upstream in the config gets a path prefix. Point an OpenAI-compatible client at `http://127.0.0.1:4141/<name>/v1`:

| Provider | Base URL to use | Forwards to |
|---|---|---|
| OpenRouter | `http://127.0.0.1:4141/openrouter/v1` | `https://openrouter.ai/api/v1` |
| Groq | `http://127.0.0.1:4141/groq/v1` | `https://api.groq.com/openai/v1` |
| Together | `http://127.0.0.1:4141/together/v1` | `https://api.together.xyz/v1` |
| Mistral | `http://127.0.0.1:4141/mistral/v1` | `https://api.mistral.ai/v1` |
| DeepSeek | `http://127.0.0.1:4141/deepseek/v1` | `https://api.deepseek.com/v1` |
| Ollama | `http://127.0.0.1:4141/ollama/v1` | `http://localhost:11434/v1` |

```python
from openai import OpenAI
client = OpenAI(base_url="http://127.0.0.1:4141/openrouter/v1", api_key=os.environ["OPENROUTER_API_KEY"])
```

Add your own (vLLM, LM Studio, an internal gateway…) in `llmtap.toml`:

```toml
[upstreams.vllm]
base = "http://gpu-box:8000"
style = "openai"          # or "anthropic"
```

…then use `http://127.0.0.1:4141/vllm/v1`. Without a prefix, requests are routed by shape: `/v1/messages` or an
`x-api-key` / `anthropic-*` header goes to Anthropic, Gemini-style requests (`:generateContent`, `x-goog-api-key`,
`?key=`) go to Gemini, Bedrock Runtime calls (SigV4-signed, or with a Bedrock API key) go to AWS Bedrock, and
everything else goes to OpenAI.

### AWS Bedrock

Point the AWS SDK's `endpoint_url` at llmtap's root URL. `InvokeModel`, `Converse` and their streaming versions are
recorded, priced, budget- and loop-checked, cached and written to cassettes like any other LLM call.

```python
import boto3
client = boto3.client("bedrock-runtime", region_name="us-east-1", endpoint_url="http://127.0.0.1:4141")
client.converse(modelId="us.anthropic.claude-sonnet-4-5-20250929-v1:0",
                messages=[{"role": "user", "content": [{"text": "hi"}]}])
```

- **SigV4-signed requests** are forwarded byte-for-byte, and llmtap reads the region from the signature. Use the root
  URL, not `/bedrock/`: the signature covers the path.
- **Bedrock API keys** (`AWS_BEARER_TOKEN_BEDROCK`) work too. With a long-term key, start llmtap with `AWS_REGION` set.
- **`--guard redact`** can't change a signed body without breaking its signature, so a SigV4 request with a secret in it
  is blocked instead. Requests made with an API key are redacted as usual.
- **Prices:** Claude models (including inference profiles, ARNs and GovCloud IDs) cost what Anthropic lists. Other
  Bedrock models get the closest match in `llmtap prices` if there is one (Llama, Mistral), which may differ from
  Bedrock's rates, or $0 (Nova, Titan). Set the right price under `[pricing_overrides]`.
- Not yet tried against the real AWS endpoint. With SigV4, llmtap forwards the `Host` value the SDK signed
  (`127.0.0.1:4141`); if AWS rejects that, use a Bedrock API key and let us know in an issue.

### Tagging requests

Group traffic by run, user or feature with headers. llmtap strips every `X-LLMTap-*` header before forwarding, so the provider never sees them (except one an AWS SigV4 signature covers, which has to reach AWS unchanged).

| Header | Becomes tag |
|---|---|
| `X-LLMTap-Session: nightly-eval-42` | `session=nightly-eval-42` |
| `X-LLMTap-Tag-Feature: summarizer` | `feature=summarizer` |
| `X-LLMTap-Tag-<Anything>: value` | `<anything>=value` |

```python
client = anthropic.Anthropic(default_headers={
    "X-LLMTap-Session": "refactor-agent-run-7",
    "X-LLMTap-Tag-Feature": "code-review",
})
```

```bash
llmtap stats --by tag:feature --since 7d     # what does each feature cost?
```

---

## 📼 Record/replay cassettes (VCR for LLMs)

Record real LLM traffic once, commit it, and your test suite replays it forever: **no API keys in CI, no cost,
no flakiness**, and it works for any language because it happens at the HTTP layer.

```bash
# 1. Record locally, with real keys
llmtap wrap --cassette tests/cassettes/llm.jsonl --mode record -- pytest

# 2. Commit the cassette
git add tests/cassettes/llm.jsonl

# 3. Replay in CI, with fake keys. Any request that isn't on tape fails with HTTP 409.
ANTHROPIC_API_KEY=fake OPENAI_API_KEY=fake \
  llmtap wrap --cassette tests/cassettes/llm.jsonl --mode replay -- pytest
```

| Mode | Behaviour |
|---|---|
| `record` | Start a fresh cassette; forward everything upstream and record every 2xx response. |
| `replay` | Serve only from the cassette. A miss returns HTTP **409** with a provider-shaped error (or goes upstream with `--allow-miss`). |
| `auto` *(default)* | Replay what's on tape, forward and record anything new. |

**Matching:** a request matches a recording when the provider, the path (query string ignored) and the JSON body are
identical, compared after canonicalising key order and dropping the volatile top-level fields `user`, `metadata`
and `request_id`. Headers (including API keys) are not part of the match. If the same request was recorded several times, the recordings are
replayed in order and the last one repeats. Streaming responses are replayed as streams.

**GitHub Actions** (there's a composite action in this repo):

```yaml
- uses: actions/checkout@v4
- uses: actions/setup-python@v5
  with: { python-version: "3.12" }
- run: pip install -e .
- uses: AshishAgrawal101/llmtap@main
  with:
    cassette: tests/cassettes/llm.jsonl
    command: pytest -q
```

Full guide with a pytest example: **[docs/cassettes.md](docs/cassettes.md)** · [examples/pytest_cassette](examples/pytest_cassette) · [examples/github-actions.yml](examples/github-actions.yml)

## 🧪 pytest plugin: free, deterministic LLM tests

```python
def test_summary(llmtap):          # `llmtap` fixture ships with the package
    out = summarize("...")         # your normal code, calling the real SDK
    assert "refund" in out.lower()
```

The first run (with real keys) records to `cassettes/<test>.jsonl`. Commit it. After that the test replays offline:
no API key, no cost, no flakiness. In CI (`CI=1`) it defaults to replay, and a request with no recording fails the test
with a message telling you to re-record (`pytest --llmtap-record`). Details: [docs/pytest-plugin.md](docs/pytest-plugin.md).

## 🩻 X-ray: what your coding agent sends

<div align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="assets/xray-light.png">
    <img src="assets/xray.png" alt="The X-ray tab: input split into system prompt, tool definitions, history and new input; tokens per MCP server and tool; and why the prompt cache missed (a timestamp in the system prompt)" width="900">
  </picture>
</div>

```bash
llmtap wrap -- claude          # use your agent as usual, then:
llmtap xray                    # today's summary
llmtap xray 3f2a               # one request, by id prefix
```

For every request, llmtap splits the input into **system prompt, tool definitions, history and new input**, scaled
to the token counts the provider reported, with what each part cost. It ranks tool definitions by size and groups
MCP tools by server ("your 14 MCP tools from 'github' add ~18k tokens to every request"), and it explains
**why the prompt cache missed**, by finding the first thing that changed since the previous request:

```
cache: MISS system prompt changed at char 2,629: '…ate: 2026-11-24 10:31…' -> '…ate: 2026-11-24 10:32…'
       (looks like a timestamp/ID that changes every request) (~10k tokens, ~$0.0345 lost)
```

Other causes it names: the cache expired (time since the last request vs the TTL), tool definitions edited or
reordered, the model changed, or an earlier message edited. `--json` for scripts. The same view is in the dashboard
(the **X-ray** tab of any request, plus a summary card) and in `llmtap report`.

```bash
llmtap whatif                                   # today's calls repriced on a set of current models
llmtap whatif claude-sonnet-5-5 gpt-5-mini      # or the ones you name
```

```
what if: 412 calls since today, actual $4.10 (claude-opus-5-5 x380, claude-haiku-5-5 x32)
  claude-sonnet-5-5        $2.46   -40%
  ...
prompt cache: ~$1.90 lost to fixable misses (system prompt changed x14 incl. 14 timestamp/ID)
```

It uses the token counts each call actually reported, so no calls are made.

Setup for Claude Code, Codex, Aider and other agents: **[docs/agents.md](docs/agents.md)**.

On a Claude Pro/Max login, or for runs you didn't wrap, `llmtap import` reads Claude Code's own session logs instead:
each call priced at API list price, plus the cache rebuilds and what caused them. The logs don't keep request bodies,
so `xray`'s exact prompt diff still needs `wrap`.

In Claude Code, `llmtap statusline` shows today's spend, cache hit rate and the last request's size in the status
bar: run `llmtap statusline --setup` for the settings snippet.

## 📊 Find where the money goes

```bash
llmtap report --since 7d -o report.html   # shareable, self-contained HTML (or --format md / json)
llmtap stats                              # ... "Potential savings from caching: $X (N duplicate requests)"
llmtap doctor                             # checks your setup and tells you how to fix it
```

The report's **waste finder** groups identical requests and tells you what `--cache` would have saved.
See [docs/report.md](docs/report.md) and a [sample report](assets/sample-report.html).

## ✂️ Spend less: `optimize` and `--auto-cache`

```bash
llmtap optimize                     # last 7 days: where the bill can shrink, ranked by dollars
llmtap optimize --since 30d --json  # the same, for scripts
```

```text
llmtap optimize · since 2026-11-28 09:00 · 1,412 calls · $38.20 spent

Free wins, no quality change: ~$14.90 (39% of spend)
 1. Turn on prompt caching                 ~$9.80
    611 Anthropic calls re-sent the same system prompt/tools (up to ~6,200 tokens) with no cache_control
    → llmtap wrap --auto-cache -- <your command>   (or add cache_control to your system prompt)
 2. Fix prompt-cache misses                ~$3.10
    14 misses: system prompt changed (14, 14 a timestamp/ID)
    → keep timestamps, IDs and per-user text out of the system prompt;  llmtap xray 3f9a1c2e shows the worst one
 3. Drop tools that are never called       ~$2.00
    9 tool definitions (~2,400 tokens per request) were sent but never called: mcp__jira__create_issue, ...
    → turn off the jira MCP server when you don't need it: no tool from it was called (Claude Code: claude mcp remove jira)

Trade-offs, test quality first:
 - Try claude-haiku-5-5                    ~$21.40
    → llmtap whatif claude-haiku-5-5
```

(An example week.) The same list is on the dashboard (**Ways to spend less**, press `s`) with copyable fixes and a button that opens the
worst cache miss in the X-ray, in `llmtap report`, at the end of every `llmtap wrap` run, and under `llmtap stats`.
It only reads what llmtap already recorded: uncached repeated prompts, cache misses with a fixable cause, cache
expiries, identical requests, tool definitions sent on every call but never used, and a cheaper model in the same
family (listed apart, since that one can change quality).

**`--auto-cache`** fixes the biggest one for you. For Anthropic requests that set no `cache_control` at all, llmtap
adds prompt-cache breakpoints on the way out: one after the system prompt (or the tools), and one at the end of the
conversation once it has a few turns. It skips prefixes shorter than the model's cacheable minimum, never touches a
request that already manages its own caching, and leaves OpenAI and Bedrock alone. What's stored and replayed is
what your app sent; the call is tagged `auto_cache` so you can see it working in `llmtap stats --by tag:auto_cache`.

```bash
llmtap wrap --auto-cache -- python app.py     # or auto_cache = true in llmtap.toml, LLMTAP_AUTO_CACHE=1
```

## 🤖 MCP server: let your agent see its own spend

```bash
claude mcp add llmtap -- llmtap mcp
```

Then ask Claude Code "what have I spent today?" or "why did that last call miss the cache?". The server is
read-only and local: four tools (`spend_summary`, `recent_requests`, `explain_request`, `optimize`) that read
llmtap's database over stdio. No network, no writes, no keys. Any MCP client works; the command is `llmtap mcp`.

## ♻️ Dev cache

```bash
llmtap wrap --cache -- python app.py                   # identical requests are served locally
llmtap serve --cache --cache-ttl 3600                  # expire entries after an hour
```

The cache uses the same matching as cassettes, stores only 2xx responses, and records what each hit
**saved** you. Cached responses show up as `cache` in the dashboard and in `llmtap stats --by source`.

## 🛡️ Secret guard

llmtap scans every outgoing request body for credentials before it leaves your machine.

```bash
llmtap wrap --guard warn   -- python app.py   # default: log findings, send unchanged
llmtap wrap --guard redact -- python app.py   # replace each match with [REDACTED:<kind>] and send
llmtap wrap --guard block  -- python app.py   # refuse the request with HTTP 400
llmtap wrap --guard block --pii -- python app.py   # also emails, phone numbers, credit cards (Luhn-checked)
```

Detects AWS access & secret keys, Anthropic, OpenAI, GitHub, Slack, Stripe and Google API keys, PEM private keys,
JWTs and generic `password=` / `api_key:`-style assignments. Previews are masked (`sk-ant-…a1b2`), so the
dashboard never shows the full secret.

### `llmtap scan`: the same check in CI and pre-commit

```bash
llmtap scan .                        # the repository: tracked + untracked files, not ignored ones
llmtap scan prompts/system.txt       # exit code 1 if anything is found
git diff | llmtap scan -
```

Besides the key patterns, `scan` looks for **your own secrets** (values in `.env`, keys stored with
`llmtap keys add`, canaries, and secret-looking environment variables such as CI secrets) in plain, base64, hex,
URL-encoded and JSON-escaped form. A pattern scanner can't tell that a base64 blob in a recorded API call is your
production token; this can. It never prints the secret, only where it came from (`PAYMENTS_TOKEN from .env`).
Key patterns are checked inside base64, hex and URL-encoded text too, so a base64'd `.env` pasted into a fixture is
caught even when it isn't yours.

```yaml
# .github/workflows/secrets.yml
name: secrets
on: [push, pull_request]
jobs:
  scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: AshishAgrawal101/llmtap-scan-action@v1
        env:                       # optional: also fail if one of these values is anywhere in the repo
          OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
        with:
          args: --exclude 'tests/fixtures/*'
```

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/AshishAgrawal101/llmtap
    rev: v0.6.0
    hooks:
      - id: llmtap-scan
```

On GitHub, findings show up on the right line of the pull request. To keep a line on purpose, add a comment
containing `llmtap:allow` to it.

Full table of detectors: **[docs/guard.md](docs/guard.md)**

## 🔑 Key vault: your AI never sees your API keys

Paste a key once and let your code, or an AI coding agent working on it, use it without seeing it:

```bash
llmtap keys add openai          # hidden prompt; stored in Windows Credential Manager / macOS Keychain / Secret Service
llmtap wrap -- python app.py    # the app gets OPENAI_API_KEY=llmtap-key-openai; llmtap sends the real key
```

Or click **Keys** in the dashboard and paste it there. llmtap swaps the placeholder for the real key on the way out,
only towards that key's own provider, and only within the limits you set per key: a daily or total dollar cap,
allowed models, an expiry date, or a pause switch. The real key is never shown again, never stored in the history and
scrubbed from anything echoed back. It keeps keys out of prompts, logs and committed files; it is not a sandbox
against programs running as you. Details: **[docs/keys.md](docs/keys.md)**

## 🚧 What may leave

A spend cap limits the bill, not what goes out. These checks look at the content of each request:

```bash
llmtap wrap -- claude                         # leak tripwire is on by default
llmtap canary add --file .env                 # plant a fake secret: if it's ever sent, something read .env
llmtap wrap --keys-only -- claude             # refuse any real API key; only llmtap-key-* placeholders get through
llmtap wrap --max-request-kb 1024 -- claude   # refuse giant uploads
```

- **Leak tripwire**: fingerprints your actual secrets (stored keys, values in `.env` files, canaries) and blocks any
  request containing one, even base64- or hex-encoded. It never guesses, so it doesn't flag lookalikes.
- **Provider-side tools are refused for stored keys**: web search and fetch, code execution, remote MCP servers and
  URLs the provider fetches itself all send data on to other sites. Allow them per key with
  `llmtap keys limit NAME --allow-server-tools`.
- **Real keys are refused** for any provider you've stored a key for, and with `--keys-only` for every provider.
  That stops a prompt injection from sending your data out under someone else's API key.

llmtap only sees LLM traffic, so an agent with network access can still `curl` data out. The real fix is a box where
llmtap is the only way out: **[docs/sandbox.md](docs/sandbox.md)**. Details: **[docs/what-may-leave.md](docs/what-may-leave.md)**

## 🧯 Budgets & loop breaker

```bash
llmtap wrap --budget-daily 5 --budget-session 1 -- python agent.py
llmtap wrap --loop-threshold 5 --loop-window 60 -- python agent.py
```

- **`--budget-daily USD`**: once today's upstream spend (since local midnight, across all runs sharing the same database) reaches the cap, requests get HTTP **429**.
- **`--budget-session USD`**: the same, for spend through this proxy process only.
- **`--max-call-usd USD`**: refuses a single call likely to cost more than this, before it's sent (one giant request with a whole repository in the context).
- **`--loop-threshold N --loop-window W`**: once the *identical* request has been sent N times within W seconds, further copies are refused with HTTP **429**. This is the classic stuck-agent pattern, and it gets stopped in seconds instead of at 3am.

Before a cap is hit you get warnings at 50, 80 and 95% (`--budget-warn 50,80,95`), for the daily and session budgets
and for each stored key's caps: in the terminal, as a dashboard banner, and with `--notify` as a desktop notification.

Refusals are returned as provider-shaped error JSON, so your SDK raises its normal error type with a clear message
(e.g. `llmtap: daily budget of $5.00 reached ($5.02 spent today)` or
`llmtap: runaway loop detected — this exact request was sent 5 times in 60s`).
Cache and cassette hits cost nothing and don't count toward budgets.

## ⚙️ Configuration

Precedence: defaults ← `llmtap.toml` ← `LLMTAP_*` env vars ← CLI flags. llmtap looks for `./llmtap.toml`, then
`~/.config/llmtap/config.toml`, or use `--config path`.

```toml
# llmtap.toml
port = 4141
cache = true
guard = "redact"
guard_pii = false
budget_daily_usd = 10.0
loop_threshold = 5
loop_window_s = 60

[upstreams.vllm]
base = "http://gpu-box:8000"
style = "openai"

[pricing_overrides."my-finetune"]          # USD per 1M tokens
input = 0.50
output = 1.50
```

Every field, env var and flag: **[docs/configuration.md](docs/configuration.md)** · full example: [llmtap.example.toml](llmtap.example.toml)

---

## 🧰 CLI cheatsheet

| Command | What it does |
|---|---|
| `llmtap demo` | Fake upstream + generated traffic + dashboard. Zero keys, zero cost. |
| `llmtap wrap [flags] -- <cmd…>` | Run a command through a fresh proxy; print a cost summary at the end |
| `llmtap serve [flags]` | Run the proxy + dashboard on `127.0.0.1:4141` |
| `llmtap env [--port N] [--shell sh\|fish\|powershell]` | Print `export …` lines: `eval "$(llmtap env)"` |
| `llmtap tail` | Stream new requests to the terminal as they happen |
| `llmtap ls [-n 20] [-q text]` | List recent requests, optionally full-text filtered |
| `llmtap show <id> [--raw]` | Full request/response for one exchange (id prefixes work) |
| `llmtap stats [--since 24h] [--by model]` | Totals and breakdowns: `model`, `provider`, `source`, `day`, `hour`, `tag:<name>` |
| `llmtap export [--format jsonl\|csv] [-o file]` | Dump everything for your own analysis |
| `llmtap report [--since 7d] [-o file]` | Self-contained HTML / Markdown / JSON cost + safety report with a waste finder |
| `llmtap doctor [--online]` | Check your setup (port, db, env vars, SQLite) and get fix hints |
| `llmtap prices [filter]` | Show the built-in price table |
| `llmtap scan [path\|.\|-]` | Scan files, folders or stdin for key patterns and your own secrets; exit 1 on findings |
| `llmtap keys [add\|limit\|remove] …` | Store API keys apps can use without seeing them, with per-key limits ([docs](docs/keys.md)) |
| `llmtap canary [add\|list\|remove]` | Plant fake secrets in `.env`; llmtap blocks and reports them if they're ever sent ([docs](docs/what-may-leave.md#canaries)) |
| `llmtap xray [id] [--since today] [--json]` | Context split, tool/MCP bloat and prompt-cache misses with their causes |
| `llmtap whatif [MODEL…] [--since today]` | What your recorded calls would have cost on other models, and with a working prompt cache |
| `llmtap optimize [--since 7d] [--json]` | Ranked ways to cut spend (caching, cache misses, duplicates, unused tools, cheaper model) with the fix for each |
| `llmtap import [claude-code] [PATH…] [--since all] [--dry-run]` | Read Claude Code's session logs into llmtap (works on a Pro/Max login) |
| `llmtap mcp [--setup]` | Read-only MCP server over stdio: `claude mcp add llmtap -- llmtap mcp` |
| `llmtap statusline [--setup]` | One line of today's spend for Claude Code's status bar |
| `llmtap clear [--yes]` | Delete recorded history |
| `llmtap version` | Print the version |

Common flags for `serve` / `wrap`: `--port --host --db --config --quiet --timeout --upstream NAME=URL[,STYLE] --cache
--no-cache --auto-cache --cache-ttl --cassette --mode --allow-miss --guard --pii --budget-daily --budget-session --loop-threshold
--loop-window --max-call-usd --budget-warn --notify --keys-only --allow-real-keys --leak-check --leak-files --max-request-kb`.

---

## 🔍 How it works

```
  your app / agent                 llmtap  (127.0.0.1:4141)                        upstream APIs
  any SDK, any language   ┌──────────────────────────────────────────────┐
                          │  1. route     /v1/messages, /groq/…, …       │
  base URL ──── request ─▶│  2. guard     secrets? warn/redact/block 400 │
                          │  3. budget    over cap / loop?        429    │
                          │  4. cassette  on tape? replay it             │
                          │  5. cache     seen before? serve it          │
                          │  6. forward   HTTPS, auth headers as-is ─────┼──▶ api.anthropic.com
  ◀─── response / SSE ────│     relay     stream chunks as they arrive ◀─┼─── api.openai.com
                          │  7. account   usage ▶ cost ▶ record          │    openrouter, groq,
                          └───────────────┬──────────────────────────────┘    ollama, vLLM, …
                                          ▼
                           SQLite  ~/.llmtap/llmtap.db
                                          ▼
                     live dashboard /_llmtap/  ·  llmtap tail / stats / ls
```

1. Your SDK talks plain HTTP to llmtap on localhost, exactly as it would to the provider.
2. llmtap picks the upstream (`/v1/messages` → Anthropic, `/groq/…` → Groq, …), runs the guard, budget and loop checks, and tries the cassette and cache.
3. Otherwise it forwards the request over HTTPS with your original auth headers, relaying streamed chunks as they arrive.
4. It parses token usage from the response (or SSE stream), prices it, stores the exchange in SQLite, and pushes it to the dashboard.

Module map and design notes: **[docs/architecture.md](docs/architecture.md)**

---

## 🥊 How does it compare?

llmtap is deliberately small: a local, zero-dependency tool for **seeing, testing and guarding** LLM traffic on your
machine and in CI. The hosted platforms do a lot we don't, so pick the right tool for the job.

| | **llmtap** | Helicone | LangSmith | LiteLLM proxy | vcrpy |
|---|:---:|:---:|:---:|:---:|:---:|
| Runs fully local, no signup | ✅ | ➖ self-host option | ➖ cloud-first | ✅ | ✅ |
| Zero code changes (base URL) | ✅ | ✅ | ➖ SDK / env tracing | ✅ | ❌ test decorators |
| Zero runtime dependencies | ✅ | ❌ | ❌ | ❌ | ❌ |
| Any language / SDK | ✅ | ✅ | ➖ Python / JS SDKs | ✅ | ❌ Python only |
| Live request dashboard | ✅ | ✅ | ✅ | ✅ | ❌ |
| Cost tracking | ✅ | ✅ | ✅ | ✅ | ❌ |
| Response cache | ✅ | ✅ | ❌ | ✅ | ❌ |
| Record/replay cassettes for CI | ✅ | ❌ | ❌ | ❌ | ✅ |
| Secret guard on prompts | ✅ | ➖ | ❌ | ➖ via guardrail plugins | ❌ |
| Spend caps | ✅ | ➖ rate limits | ❌ | ✅ | ❌ |
| Runaway-loop breaker | ✅ | ❌ | ❌ | ❌ | ❌ |
| Team workspaces, hosted history, alerts | ❌ | ✅ | ✅ | ➖ | ❌ |
| Evals, datasets, prompt management | ❌ | ➖ | ✅ | ❌ | ❌ |
| Provider translation, fallbacks, load balancing | ❌ | ➖ | ❌ | ✅ | ❌ |

✅ yes · ➖ partial / depends on setup · ❌ no. Based on public docs at the time of writing; if we got something wrong, please open a PR.

**They combine well:** run llmtap in front of a LiteLLM proxy (add it as an upstream), or use llmtap for local dev and
CI while production traces go to your hosted platform.

---

## ❓ FAQ

<details>
<summary><b>Does my data leave my machine?</b></summary>

Only the upstream call you were going to make anyway. llmtap has no telemetry, no accounts and no cloud
component. History lives in a local SQLite file (`~/.llmtap/llmtap.db`, override with `--db`, `LLMTAP_DB_PATH` or `LLMTAP_HOME`), and
`llmtap clear` deletes it. Request headers, where your API keys live, are forwarded but not stored. Prompts and responses
*are* stored locally; use `--guard redact` if you don't want secrets in them, since redacted text is what gets stored.
</details>

<details>
<summary><b>How much overhead does it add?</b></summary>

One extra hop over loopback plus a regex scan and a SQLite insert per request, which is small next to LLM latency.
Streaming responses are relayed chunk by chunk as they arrive, never buffered, and llmtap records time-to-first-token for you.
</details>

<details>
<summary><b>Does streaming work?</b></summary>

Yes. Anthropic Messages streaming, OpenAI Chat Completions streaming and the OpenAI Responses API streaming events are all
relayed live and parsed for usage. For OpenAI chat streams, usage is only sent when you pass
`stream_options={"include_usage": True}`. Without it, llmtap estimates tokens and marks the numbers as *estimated*.
</details>

<details>
<summary><b>Is this an HTTPS-intercepting (MITM) proxy?</b></summary>

No. You don't install certificates and it doesn't use `HTTP_PROXY`. Your app talks plain HTTP to `127.0.0.1`
by base URL, and llmtap makes a normal, verified HTTPS request upstream. Tools that call the provider from their own cloud
(rather than from your machine) can't be pointed at a local proxy.
</details>

<details>
<summary><b>Which models are priced?</b></summary>

Claude (3.x, 4.x, 4.5, 5 families, also as AWS Bedrock model IDs and inference profiles), GPT-4o / 4.1 / 5 families, o1 / o3 / o4-mini,
OpenAI embeddings, Gemini, and common Llama / Mixtral / DeepSeek names. Local models (Ollama) are $0. Run `llmtap prices` to see the table, and
add or override prices under `[pricing_overrides]` in `llmtap.toml`. Unknown models are recorded with cost $0.

Costs follow what the response reports: long-prompt rate cards (Claude Haiku 5.5 above 100K tokens, Gemini Pro above
200K, ...), Anthropic fast mode (2x), 1-hour cache writes (2x input), web searches ($10 per 1,000) and OpenAI's flex
tier (half price).
</details>

<details>
<summary><b>Can I expose it on my network?</b></summary>

It binds to `127.0.0.1` by default. The dashboard has no authentication and shows full prompts, so only use
`--host 0.0.0.0` on a network you trust. See [SECURITY.md](SECURITY.md).
</details>

<details>
<summary><b>Why does my SDK retry on a cassette miss?</b></summary>

The official Anthropic and OpenAI SDKs retry HTTP 409. Set `max_retries=0` on clients used in replayed tests so a
miss fails immediately. See [docs/cassettes.md](docs/cassettes.md).
</details>

---

## 🗺️ Roadmap

Ideas we'd love help with. None of these exist yet:

- [ ] Gemini `countTokens` and embeddings endpoints (`generateContent` routing already works)
- [ ] Configurable cassette matching (ignore fields, fuzzy match on model)
- [ ] `llmtap diff` between two cassettes or two runs
- [ ] Per-tag budgets (e.g. cap a single feature or session)
- [ ] Homebrew formula and a single-file zipapp release

Have a better idea? [Open an issue](https://github.com/AshishAgrawal101/llmtap/issues/new/choose).

## 🤝 Contributing

PRs are very welcome, especially new price entries, guard detectors, upstream presets and integration snippets.
The one hard rule is **standard library only**. See [CONTRIBUTING.md](CONTRIBUTING.md).

```bash
git clone https://github.com/AshishAgrawal101/llmtap && cd llmtap
pip install -e ".[dev]" && pytest -q
```

## 📄 License

[MIT](LICENSE) © 2026 llmtap contributors

<div align="center"><sub>If llmtap saved you money or a 3am page, a ⭐ helps others find it.</sub></div>
