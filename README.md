# Substack-Radar

[![MIT License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Live Substack Radar](https://img.shields.io/badge/live-r7ai.xyz%2Fsubstack-22d3ee)](https://r7ai.xyz/substack)
[![MCP 2025-03-26](https://img.shields.io/badge/MCP-2025--03--26-0ea5e9)](https://r7ai.xyz/substack/api/mcp)
[![GHCR Multi-Arch](https://img.shields.io/badge/GHCR-amd64%20%7C%20arm64-334155)](https://github.com/R7lab/substack-radar/pkgs/container/substack-radar)
[![Zero Dependencies](https://img.shields.io/badge/python-3.12%20stdlib%20only-10b981)](pyproject.toml)
[![Glama MCP Server](https://glama.ai/mcp/servers/R7lab/substack-radar/badges/score.svg)](https://glama.ai/mcp/servers/R7lab/substack-radar)
[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-r7lab-substack-radar-93ed098f/badge.svg)](https://www.tensorblock.co/mcp/servers/github-r7lab-substack-radar-93ed098f)


**Zero-Key Substack Newsletter Archives, Cleaned Full-Article Markdown, All 35 Official Category Leaderboards & Global Post/Note Search — Pure Python 3.12 Stdlib (zero pip dependencies), SSRF-Hardened CLI & MCP 2025-03-26 Server.**

- **Live Substack-Radar Portal**: [https://r7ai.xyz/substack](https://r7ai.xyz/substack)
- **Remote Streamable-HTTP MCP**: `https://r7ai.xyz/substack/api/mcp` *(Official MCP Registry: `io.github.R7lab/substack-radar`)*
- **Docker Stdio MCP (Multi-Arch)**: `docker run -i --rm ghcr.io/r7lab/substack-radar:1.0.0`
- **Pay-Per-Call x402 v2 REST (`$0.01` Base/Polygon USDC)**: `POST https://r7ai.xyz/mcp/v1/substack` ([x402scan listing](https://www.x402scan.com/server/b9a9f5ab-7e7d-495c-84e3-fb55700a2902))
- **Bulk 500+ Record Apify Store Actor (PPE)**: [apify.com/r7lab/substack-newsletter-scraper](https://apify.com/r7lab/substack-newsletter-scraper)

---

## Pure Python Stdlib SSRF-Hardened Engine

Substack-Radar runs with **zero external pip dependencies** and **zero API keys**, using Python's standard library (`urllib.request`, `html.parser`, `ipaddress`, `socket`, `asyncio`):

| Capability | Upstream Substack API | Highlights |
|---|---|---|
| **Publication Archives & Single Essays** | `https://<domain>/api/v1/archive` + `/api/v1/posts/<slug>` | Supports `*.substack.com`, custom domains (`newsletter.pragmaticengineer.com`), `@handle`, and direct `/p/<slug>` URLs with pure-stdlib HTML-to-Markdown cleaning (strips subscribe/paywall/share widgets) |
| **All 35 Category Leaderboards** | `https://substack.com/api/v1/category/leaderboard/<id>/<ranking>` | Official `paid` (Bestsellers), `trending` (Rising), and `all` (Top Overall) rankings across all 35 verticals with category aliases (`tech`, `ai`, `investing`, `politics`, `web3`), bestseller badges & subscriber order-of-magnitude tiers |
| **Global Post & Note Search** | `https://substack.com/api/v1/top/search` | Network-wide keyword search across essays (`posts`), short-form Notes (`notes`), or `all`, with opaque cursor pagination (`next_cursor`) and optional full cleaned Markdown enrichment |
| **SSRF Guard & Redirect Validation** | `validate_public_url` + `_SsrfSafeRedirectHandler` | Rejects raw IPv4/IPv6 literals, IPv4-mapped IPv6, `localhost`/`.local`/`.internal`/`.arpa`, non-default ports, embedded credentials, and private/loopback/link-local DNS resolutions on every initial request and redirect hop |

---

## Connect via MCP (Claude Code / Claude Desktop / Cursor)

Substack-Radar implements **MCP `2025-03-26`** with full `annotations`, strict `inputSchema`, strict `outputSchema`, and dual `content` + `structuredContent` across both **Remote Streamable-HTTP** and **Local Multi-Arch Docker / Python Stdio** transports.

### Option A — Remote Zero-Key MCP (`https://r7ai.xyz/substack/api/mcp`)

```bash
claude mcp add --transport http substack-radar https://r7ai.xyz/substack/api/mcp
```

Or add to Claude Desktop / Cursor config:

```json
{
  "mcpServers": {
    "substack-radar": {
      "url": "https://r7ai.xyz/substack/api/mcp",
      "transport": "streamable-http"
    }
  }
}
```

### Option B — Local Multi-Arch Docker Stdio (`ghcr.io/r7lab/substack-radar:1.0.0`)

Runs as non-root (`10001:10001`) on `linux/amd64` and `linux/arm64` with zero API keys and no rate limit:

```bash
docker run -i --rm ghcr.io/r7lab/substack-radar:1.0.0
```

Claude Desktop / Cursor MCP config:

```json
{
  "mcpServers": {
    "substack-radar-local": {
      "command": "docker",
      "args": ["run", "-i", "--rm", "ghcr.io/r7lab/substack-radar:1.0.0"]
    }
  }
}
```

### Try Online on Glama

View the Substack-Radar MCP server listing on [Glama (`R7lab/substack-radar`)](https://glama.ai/mcp/servers/R7lab/substack-radar) to:
- Browse all 3 MCP tools, schemas, and the live quality score badge.
- Test the server online before installing using [Glama MCP Inspector](https://glama.ai/mcp/inspector).

### MCP Tools

1. **`get_substack_archive`** — Fetch latest (`sort='new'`) or top (`sort='top'`) posts from any `*.substack.com` publication, custom-domain newsletter, `@handle`, or direct `/p/<slug>` URL (`limit` `1..20`, optional `include_body=true` for full cleaned Markdown & plain text, paywall flag, word count, reactions, comments, restacks, author bylines, and tags).
2. **`get_substack_leaderboard`** — Fetch official Substack category leaderboards (`ranking`: `paid`, `trending`, or `all`) across all 35 categories (`technology`, `finance`, `business`, `culture`, `us-politics`, `crypto`, `science`, etc., plus aliases like `ai`, `tech`, `investing`, `web3`), returning rank, publication domain, author handle, bestseller tier, and subscriber order-of-magnitude tiers.
3. **`search_substack_posts`** — Search globally across Substack newsletter essays and Notes (`content_type`: `all`, `posts`, or `notes`) by keyword with opaque cursor pagination (`cursor` from `data.next_cursor`, `limit` `1..20`) and optional `include_body=true` Markdown enrichment.

---

## CLI Usage (Zero Dependencies)

No `pip install` required — runs directly on Python 3.11+ stdlib:

```bash
# Optional: install console entrypoints (`substack-radar` and `substack-radar-mcp`)
pip install --no-deps .

# 1. Fetch latest essays from any Substack or custom-domain newsletter (with optional full Markdown)
python3 substack_radar.py --mode archive --publication garymarcus.substack.com --limit 10
python3 substack_radar.py --mode archive --publication newsletter.pragmaticengineer.com --sort top --include-body --limit 3 --json

# 2. Fetch official Substack category leaderboards across all 35 verticals
python3 substack_radar.py --mode leaderboard --category technology --ranking paid --limit 10
python3 substack_radar.py --mode leaderboard --category finance --ranking trending --limit 10 --json

# 3. Search Substack posts and Notes globally with cursor pagination
python3 substack_radar.py --mode search --query "AI agents" --content-type posts --limit 10
python3 substack_radar.py --mode search --query "semiconductors" --content-type all --limit 10 --json

# 4. Run local MCP 2025-03-26 NDJSON stdio server
python3 substack_radar.py --stdio
```

---

## Bulk & Pay-Per-Call APIs

- **LIVE Apify Store Actor (bulk 500+ post archives & multi-category leaderboards)**: [https://apify.com/r7lab/substack-newsletter-scraper](https://apify.com/r7lab/substack-newsletter-scraper)
- **x402 v2 Micropayment REST (`$0.01` Base/Polygon USDC, up to 50 posts/call, zero signup)**: `POST https://r7ai.xyz/mcp/v1/substack` ([x402scan](https://www.x402scan.com/server/b9a9f5ab-7e7d-495c-84e3-fb55700a2902))
- **Live Substack-Radar Portal**: [https://r7ai.xyz/substack](https://r7ai.xyz/substack)

---

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT — © 2026 R7Lab
