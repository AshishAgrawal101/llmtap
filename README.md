# llmtap

[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-ashishagrawal101-llmtap-947a3845/badge.svg)](https://www.tensorblock.co/mcp/servers/github-ashishagrawal101-llmtap-947a3845)

llmtap is a local proxy for debugging LLM calls. It shows what your app sent, which parts of the prompt changed, and how many tokens the provider read from cache.

[PyPI](https://pypi.org/project/llmtap-proxy/) · [SDK setup](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/integrations.md) · [Coding agents](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/agents.md) · [Changelog](https://github.com/AshishAgrawal101/llmtap/blob/main/CHANGELOG.md)

<a name="-30-second-start"></a>

## Find a cache miss

An agent puts the time at the top of its system prompt. One digit changes and the next request misses the cache.

**[Compare the prompts in your browser](https://ashishagrawal101.github.io/llmtap/)** or [open the sample dashboard](https://ashishagrawal101.github.io/llmtap/dashboard/) and select **Find the miss**. Both work without an install or API key.

Already use Claude Code? [Make a receipt from your local sessions](https://ashishagrawal101.github.io/llmtap/receipt/) to see how often the cache rebuilt. The image leaves out prompts, project names and costs.

![The llmtap dashboard shows a cache hit, then a miss when the time in the system prompt changes from 14:02 to 14:07.](https://raw.githubusercontent.com/AshishAgrawal101/llmtap/main/assets/prompt-cache-demo.gif)

Try it with [uv](https://docs.astral.sh/uv/). The demo runs locally with simulated requests and needs no API key.

```bash
uvx --from llmtap-proxy llmtap demo --count 5
```

If you use pip, run `python -m pip install llmtap-proxy` with Python 3.11 or newer, then `llmtap demo --count 5`.

1. In the dashboard, search for `agent-run-42`. You should see three requests.
2. Open the middle request, select **X-ray** and scroll to **Prompt cache**. It shows a hit.
3. Open the newest request. Look at the first line of the system prompt.

```diff
- Current time: 14:02
+ Current time: 14:07
```

The requests ran seconds apart. Those times are part of the prompt. If you see this in your app, try moving the clock after the reusable instructions and check your provider’s cache reads again.

Press **Ctrl+C** to stop the demo. It uses a temporary database.

## Inspect your own app

In a Python environment with a working OpenAI or Anthropic client, replace `app.py` with a script that makes a couple of related calls.

```bash
python -m pip install llmtap-proxy
llmtap wrap -- python app.py
llmtap xray
```

`wrap` points the SDK at the proxy for that run. If you see no traffic, check whether the client sets its own base URL. After your script finishes, run `llmtap serve` to browse the recorded requests.

**Live calls go to your provider and can cost money.** llmtap stores prompts and responses in a local SQLite database. Use non-sensitive test data and keep recordings private.

[What did you find on your first run?](https://github.com/AshishAgrawal101/llmtap/discussions/22) A sentence about your setup and what worked or got in the way is plenty. Leave out logs and credentials.

<a name="-features"></a>

## Common tasks

| Task | Start here |
| --- | --- |
| Inspect a running app | `llmtap wrap -- python app.py` or [configure the SDK](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/integrations.md) |
| Find expensive requests | `llmtap optimize` ranks possible savings from recorded usage |
| Inspect Claude Code sessions | `llmtap import --dry-run` previews the [local log import](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/agents.md). Subscription costs are API price estimates |
| Repeat a test offline | [Record a response with pytest](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/pytest-plugin.md) or [replay a cassette in CI](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/cassettes.md) |
| Check prompts for credentials | [Choose whether to warn, redact or block](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/guard.md) |
| Set a budget or stop a loop | [Configure spending and repetition limits](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/configuration.md) |

llmtap uses the Python standard library. Any client that lets you change its base URL can send requests through the proxy.

<div align="center">
  <a href="https://raw.githubusercontent.com/AshishAgrawal101/llmtap/v1.1.0/assets/demo.gif">Watch the full dashboard tour</a><br><br>
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/AshishAgrawal101/llmtap/v1.1.0/assets/dashboard-light.png">
    <img src="https://raw.githubusercontent.com/AshishAgrawal101/llmtap/v1.1.0/assets/dashboard.png" alt="The llmtap dashboard: spend, requests, tokens, cache savings, leaks caught, spend by model, context X-ray and the live request feed" width="900">
  </picture>
  <br><sub>The live dashboard at <code>http://127.0.0.1:4141/_llmtap/</code>. Works offline, no CDN, no account.</sub>
</div>

---

<a name="-usage"></a>

## Connect a client

### Run a command with `llmtap wrap`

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

### Start the proxy separately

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
**[docs/integrations.md](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/integrations.md)**.

### Route other providers with `/<name>/`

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

<a name="-recordreplay-cassettes-vcr-for-llms"></a>

## Record and replay requests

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

Full guide with a pytest example: **[docs/cassettes.md](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/cassettes.md)** · [examples/pytest_cassette](https://github.com/AshishAgrawal101/llmtap/tree/main/examples/pytest_cassette) · [examples/github-actions.yml](https://github.com/AshishAgrawal101/llmtap/blob/main/examples/github-actions.yml)

<a name="-pytest-plugin-free-deterministic-llm-tests"></a>

## Use pytest fixtures

```python
def test_summary(llmtap):          # `llmtap` fixture ships with the package
    out = summarize("...")         # your normal code, calling the real SDK
    assert "refund" in out.lower()
```

The first run (with real keys) records to `cassettes/<test>.jsonl`. Commit it. After that the test replays offline:
no API key, no cost, no flakiness. In CI (`CI=1`) it defaults to replay, and a request with no recording fails the test
with a message telling you to re-record (`pytest --llmtap-record`). Details: [docs/pytest-plugin.md](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/pytest-plugin.md).

<a name="-x-ray-what-your-coding-agent-sends"></a>

## Inspect the prompt with X-ray

<div align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/AshishAgrawal101/llmtap/v1.1.0/assets/xray-light.png">
    <img src="https://raw.githubusercontent.com/AshishAgrawal101/llmtap/v1.1.0/assets/xray.png" alt="The X-ray tab: input split into system prompt, tool definitions, history and new input; tokens per MCP server and tool; and why the prompt cache missed (a timestamp in the system prompt)" width="900">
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

Setup for Claude Code, Codex, Aider and other agents: **[docs/agents.md](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/agents.md)**.

On a Claude Pro/Max login, or for runs you didn't wrap, `llmtap import` reads Claude Code's own session logs instead:
each call priced at API list price, plus the cache rebuilds and what caused them. The logs don't keep request bodies,
so `xray`'s exact prompt diff still needs `wrap`.

In Claude Code, `llmtap statusline` shows today's spend, cache hit rate and the last request's size in the status
bar: run `llmtap statusline --setup` for the settings snippet.

<a name="-find-where-the-money-goes"></a>

## Cost reports

```bash
llmtap report --since 7d -o report.html   # shareable, self-contained HTML (or --format md / json)
llmtap stats                              # ... "Potential savings from caching: $X (N duplicate requests)"
llmtap doctor                             # checks your setup and tells you how to fix it
```

The report's **waste finder** groups identical requests and tells you what `--cache` would have saved.
See [docs/report.md](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/report.md) and a [sample report](https://github.com/AshishAgrawal101/llmtap/blob/main/assets/sample-report.html).

<a name="-spend-less-optimize-and---auto-cache"></a>

## Caching and cost estimates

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

<a name="-mcp-server-let-your-agent-see-its-own-spend"></a>

## Query usage through MCP

```bash
claude mcp add llmtap -- llmtap mcp
```

Then ask Claude Code "what have I spent today?" or "why did that last call miss the cache?". The server is
read-only and local: four tools (`spend_summary`, `recent_requests`, `explain_request`, `optimize`) that read
llmtap's database over stdio. No network, no writes, no keys. Any MCP client works; the command is `llmtap mcp`.

<a name="-dev-cache"></a>

## Development cache

```bash
llmtap wrap --cache -- python app.py                   # identical requests are served locally
llmtap serve --cache --cache-ttl 3600                  # expire entries after an hour
```

The cache uses the same matching as cassettes, stores only 2xx responses, and records what each hit
**saved** you. Cached responses show up as `cache` in the dashboard and in `llmtap stats --by source`.

<a name="-secret-guard"></a>

## Secret guard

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

### Run `llmtap scan` in CI and pre-commit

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

Full table of detectors: **[docs/guard.md](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/guard.md)**

<a name="-key-vault-your-ai-never-sees-your-api-keys"></a>

## Key vault

Paste a key once and let your code, or an AI coding agent working on it, use it without seeing it:

```bash
llmtap keys add openai          # hidden prompt; stored in Windows Credential Manager / macOS Keychain / Secret Service
llmtap wrap -- python app.py    # the app gets OPENAI_API_KEY=llmtap-key-openai; llmtap sends the real key
```

Or click **Keys** in the dashboard and paste it there. llmtap swaps the placeholder for the real key on the way out,
only towards that key's own provider, and only within the limits you set per key: a daily or total dollar cap,
allowed models, an expiry date, or a pause switch. The real key is never shown again, never stored in the history and
scrubbed from anything echoed back. It keeps keys out of prompts, logs and committed files; it is not a sandbox
against programs running as you. Details: **[docs/keys.md](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/keys.md)**

<a name="-what-may-leave"></a>

## Control outbound data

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
llmtap is the only way out: **[docs/sandbox.md](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/sandbox.md)**. Details: **[docs/what-may-leave.md](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/what-may-leave.md)**

<a name="-budgets--loop-breaker"></a>

## Budgets and loop detection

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

<a name="-configuration"></a>

## Configuration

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

Every field, env var and flag: **[docs/configuration.md](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/configuration.md)** · full example: [llmtap.example.toml](https://github.com/AshishAgrawal101/llmtap/blob/main/llmtap.example.toml)

---

<a name="-cli-cheatsheet"></a>

## Command reference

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
| `llmtap keys [add\|limit\|remove] …` | Store API keys apps can use without seeing them, with per-key limits ([docs](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/keys.md)) |
| `llmtap canary [add\|list\|remove]` | Plant fake secrets in `.env`; llmtap blocks and reports them if they're ever sent ([docs](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/what-may-leave.md#canaries)) |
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

<a name="-how-it-works"></a>

## How it works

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

Module map and design notes: **[docs/architecture.md](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/architecture.md)**

---

<a name="-how-does-it-compare"></a>

## Comparison

<details>
<summary>Compare local debugging, testing and hosted tools</summary>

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

</details>

---

<a name="-faq"></a>

## FAQ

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
`--host 0.0.0.0` on a network you trust. See [SECURITY.md](https://github.com/AshishAgrawal101/llmtap/blob/main/SECURITY.md).
</details>

<details>
<summary><b>Why does my SDK retry on a cassette miss?</b></summary>

The official Anthropic and OpenAI SDKs retry HTTP 409. Set `max_retries=0` on clients used in replayed tests so a
miss fails immediately. See [docs/cassettes.md](https://github.com/AshishAgrawal101/llmtap/blob/main/docs/cassettes.md).
</details>

---

<a name="-roadmap"></a>

## Roadmap

Ideas we'd love help with. None of these exist yet:

- [ ] Gemini `countTokens` and embeddings endpoints (`generateContent` routing already works)
- [ ] Configurable cassette matching (ignore fields, fuzzy match on model)
- [ ] `llmtap diff` between two cassettes or two runs
- [ ] Per-tag budgets (e.g. cap a single feature or session)
- [ ] Homebrew formula and a single-file zipapp release

Have a better idea? [Open an issue](https://github.com/AshishAgrawal101/llmtap/issues/new/choose).

<a name="-contributing"></a>

## Contributing

PRs are very welcome, especially new price entries, guard detectors, upstream presets and integration snippets.
The one hard rule is **standard library only**. See [CONTRIBUTING.md](https://github.com/AshishAgrawal101/llmtap/blob/main/CONTRIBUTING.md).

```bash
git clone https://github.com/AshishAgrawal101/llmtap && cd llmtap
pip install -e ".[dev]" && pytest -q
```

<a name="-license"></a>

## License

[MIT](https://github.com/AshishAgrawal101/llmtap/blob/main/LICENSE) © 2026 llmtap contributors
