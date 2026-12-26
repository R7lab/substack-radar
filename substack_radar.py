#!/usr/bin/env python3
"""Substack-Radar — Zero-Key Substack Archives, Leaderboards & Search CLI & MCP 2025-03-26 Server.

Pure Python 3.12 stdlib (zero pip dependencies!).

Provides:
  1. Pure-HTTP CLI across 3 modes (`archive`, `leaderboard`, `search`):
       substack-radar --mode archive --publication garymarcus.substack.com --limit 10 --json
       substack-radar --mode leaderboard --category technology --ranking paid --limit 10
       substack-radar --mode search --query "AI agents" --content-type posts --limit 10 --json
  2. Local MCP 2025-03-26 NDJSON stdio server (`substack-radar --stdio` / `substack-radar-mcp`)
     exposing the exact same 3 Glama Grade-A tools live at `https://r7ai.xyz/substack/api/mcp`
     with identical `annotations`, `inputSchema`, `outputSchema`, and dual `content` +
     `structuredContent`:
       - `get_substack_archive`
       - `get_substack_leaderboard`
       - `search_substack_posts`
"""

from __future__ import annotations

import argparse
import asyncio
import json
import socket
import sys
import time
from typing import Any, Callable

import substack_engine as engine

MCP_PROTOCOL_VERSION = "2025-03-26"
MCP_SERVER_NAME = "substack-radar"
MCP_SERVER_VERSION = "1.0.0"
MCP_MAX_BATCH_SIZE = 20

PUBLIC_BASE_URL = engine.PUBLIC_BASE_URL
REMOTE_MCP_URL = engine.REMOTE_MCP_URL
X402_REST_URL = engine.X402_REST_URL
APIFY_ACTOR_URL = engine.APIFY_ACTOR_URL
GITHUB_REPO_URL = engine.GITHUB_REPO_URL
X402SCAN_SERVER_URL = "https://www.x402scan.com/server/b9a9f5ab-7e7d-495c-84e3-fb55700a2902"

CAP_SUBSTACK_MAX_ITEMS = 20
DEFAULT_TOOL_TIMEOUT_S = 25.0

_META_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "server": {"type": "string"},
        "tool": {"type": "string"},
        "elapsed_ms": {"type": "integer"},
        "web_ui": {"type": "string"},
        "remaining_free_calls_this_hour": {"type": "integer"},
        "bulk_unlimited_apify": {"type": "string"},
        "bulk_actor_apify": {"type": "string"},
        "x402_rest_api": {"type": "string"},
        "open_source_mcp": {"type": "string"},
        "transport": {"type": "string"},
    },
    "required": ["server", "tool", "elapsed_ms"],
}


def _envelope_output_schema(data_schema: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "tool": {"type": "string"},
            "data": data_schema,
            "_meta": _META_OUTPUT_SCHEMA,
        },
        "required": ["tool", "data", "_meta"],
    }


MCP_TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "get_substack_archive",
        "description": (
            "Fetch latest or top posts (with optional full cleaned Markdown body, plain text, paywall flag, "
            "word count, reactions, comments, restacks, author bylines, and tags) from any *.substack.com "
            "publication, custom-domain Substack newsletter (e.g. garymarcus.substack.com, "
            "newsletter.pragmaticengineer.com), @handle, or direct /p/<slug> post URL. Use this tool when "
            "you already know the target publication or direct post URL (use get_substack_leaderboard to "
            "discover top-ranked paid or rising newsletters across all 35 Substack categories, or "
            "search_substack_posts to search globally across all Substack posts and Notes by keyword). "
            "Parameters: required `publication` (2-200 chars; private, loopback, and non-public hosts are "
            "rejected by the SSRF guard), `sort` ('new' default for chronological latest or 'top' for most "
            "popular; ignored for direct /p/<slug> URLs), `limit` (integer 1-20, default 10), and "
            "`include_body` (boolean, default false; automatically true for direct /p/<slug> URLs; when true, "
            "fetches full cleaned Markdown via /api/v1/posts/<slug>, increasing latency from ~0.4-1.2s to "
            "~1.5-5s). Returns JSON `{tool, data: {mode, publication, sort, include_body, count, records[], "
            "bulk_actor_url}, _meta}`; missing/invalid `publication`, unknown keys, invalid `sort`, or "
            "SSRF-blocked hosts return `isError: true` (`invalid_arguments`), upstream HTTP failures return "
            "`isError: true` (`tool_execution_error`), timeouts return `isError: true` (`tool_timeout`), and "
            "empty archives return `count: 0`, `records: []`. Read-only public API query with zero state "
            "mutation, no API key required, 15 free calls/hour per IP on hosted remote (unlimited local "
            "stdio), 25s max timeout. For zero-rate-limit paid runs up to 50 posts/call ($0.01 Base/Polygon "
            f"USDC via x402 v2), call POST {X402_REST_URL}; for bulk 500+ post archives, use "
            f"{APIFY_ACTOR_URL}."
        ),
        "annotations": {
            "title": "Fetch Substack Publication Archive & Full Markdown",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
        "inputSchema": {
            "type": "object",
            "properties": {
                "publication": {
                    "type": "string",
                    "description": (
                        "Substack subdomain, custom newsletter domain, @handle, or direct /p/<slug> post URL "
                        "(e.g. 'garymarcus.substack.com', 'newsletter.pragmaticengineer.com', '@garymarcus'). "
                        "Private/loopback hosts are rejected."
                    ),
                    "minLength": 2,
                    "maxLength": 200,
                },
                "sort": {
                    "type": "string",
                    "enum": ["new", "top"],
                    "description": (
                        "Archive sort order: 'new' (latest posts, default) or 'top' (most popular). "
                        "Ignored for single /p/<slug> URLs."
                    ),
                    "default": "new",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": CAP_SUBSTACK_MAX_ITEMS,
                    "description": (
                        f"Maximum archive posts to return (integer 1..{CAP_SUBSTACK_MAX_ITEMS}, default 10)."
                    ),
                    "default": 10,
                },
                "include_body": {
                    "type": "boolean",
                    "description": (
                        "When true, fetches full cleaned Markdown (bodyMarkdown) and plain text (bodyText) "
                        "per post (default false for low latency)."
                    ),
                    "default": False,
                },
            },
            "required": ["publication"],
            "additionalProperties": False,
        },
        "outputSchema": _envelope_output_schema(
            {
                "type": "object",
                "properties": {
                    "mode": {"type": "string", "const": "archive"},
                    "publication": {"type": "string"},
                    "sort": {"type": "string", "enum": ["new", "top"]},
                    "include_body": {"type": "boolean"},
                    "count": {"type": "integer"},
                    "records": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "recordType": {"type": "string"},
                                "title": {"type": ["string", "null"]},
                                "subtitle": {"type": ["string", "null"]},
                                "canonicalUrl": {"type": ["string", "null"]},
                                "publicationDomain": {"type": ["string", "null"]},
                                "author": {"type": ["string", "null"]},
                                "publishedAt": {"type": ["string", "null"]},
                                "isPaywalled": {"type": "boolean"},
                                "wordCount": {"type": ["integer", "null"]},
                                "reactions": {"type": ["integer", "null"]},
                                "comments": {"type": ["integer", "null"]},
                                "restacks": {"type": ["integer", "null"]},
                                "tags": {"type": "array", "items": {"type": "string"}},
                                "bodyMarkdown": {"type": ["string", "null"]},
                                "bodyText": {"type": ["string", "null"]},
                            },
                        },
                    },
                    "bulk_actor_url": {"type": "string"},
                },
                "required": [
                    "mode",
                    "publication",
                    "sort",
                    "include_body",
                    "count",
                    "records",
                    "bulk_actor_url",
                ],
            }
        ),
    },
    {
        "name": "get_substack_leaderboard",
        "description": (
            "Fetch official Substack category leaderboards ('paid' bestsellers, 'trending' rising, or 'all' "
            "top overall) across all 35 official Substack categories (technology, finance, business, culture, "
            "us-politics, crypto, science, food, health, etc.), including rank, publication domain, author "
            "handle, bestseller badge tier, and subscriber order-of-magnitude tiers. Use this tool to discover "
            "top-performing or rising newsletters by vertical (use get_substack_archive to fetch essays and "
            "full Markdown from a specific publication once identified, or search_substack_posts to search "
            "globally across Substack posts and Notes by keyword). Parameters: `category` (optional, default "
            "'technology', max 64 chars; accepts any of the 35 official slugs, display names, or aliases such "
            "as 'tech', 'ai', 'investing', 'politics', 'web3'), `ranking` ('paid' default for Bestsellers, "
            "'trending' for Rising, or 'all' for Top Overall), and `limit` (integer 1-20, default 10). "
            "Returns JSON `{tool, data: {mode, category, category_name, ranking, leaderboard_title, count, "
            "records[], bulk_actor_url}, _meta}`; unknown categories, invalid `ranking`, or unexpected "
            "parameters return `isError: true` (`invalid_arguments`), upstream HTTP errors return "
            "`isError: true` (`tool_execution_error`), and timeouts return `isError: true` (`tool_timeout`). "
            "Read-only public API query with zero state mutation, no API key required, 15 free calls/hour "
            "per IP on hosted remote (unlimited local stdio), ~0.4-1.2s typical latency, 25s max timeout. "
            f"For zero-rate-limit paid runs ($0.01 Base/Polygon USDC via x402 v2), call POST {X402_REST_URL}; "
            f"for bulk multi-category leaderboards up to 500 publications, use {APIFY_ACTOR_URL}."
        ),
        "annotations": {
            "title": "Fetch Substack Category Leaderboards (35 Categories)",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
        "inputSchema": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "description": (
                        "Substack category slug, name, or alias across all 35 categories "
                        "(e.g. 'technology', 'finance', 'business', 'culture', 'us-politics', 'crypto', 'science', 'ai')."
                    ),
                    "default": "technology",
                    "maxLength": 64,
                },
                "ranking": {
                    "type": "string",
                    "enum": ["paid", "trending", "all"],
                    "description": (
                        "Leaderboard type: 'paid' (Bestsellers, default), 'trending' (Rising), or 'all' (Top Overall)."
                    ),
                    "default": "paid",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": CAP_SUBSTACK_MAX_ITEMS,
                    "description": (
                        f"Maximum ranked publications to return (integer 1..{CAP_SUBSTACK_MAX_ITEMS}, default 10)."
                    ),
                    "default": 10,
                },
            },
            "additionalProperties": False,
        },
        "outputSchema": _envelope_output_schema(
            {
                "type": "object",
                "properties": {
                    "mode": {"type": "string", "const": "leaderboard"},
                    "category": {"type": ["string", "null"]},
                    "category_name": {"type": ["string", "null"]},
                    "ranking": {"type": "string", "enum": ["paid", "trending", "all"]},
                    "leaderboard_title": {"type": ["string", "null"]},
                    "count": {"type": "integer"},
                    "records": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "recordType": {"type": "string"},
                                "rank": {"type": "integer"},
                                "publicationName": {"type": ["string", "null"]},
                                "publicationDomain": {"type": ["string", "null"]},
                                "publicationUrl": {"type": ["string", "null"]},
                                "author": {"type": ["string", "null"]},
                                "authorHandle": {"type": ["string", "null"]},
                                "paidTier": {"type": ["string", "null"]},
                                "subscriberTier": {"type": ["string", "null"]},
                                "bestsellerTier": {"type": ["integer", "null"]},
                            },
                        },
                    },
                    "bulk_actor_url": {"type": "string"},
                },
                "required": [
                    "mode",
                    "category",
                    "category_name",
                    "ranking",
                    "leaderboard_title",
                    "count",
                    "records",
                    "bulk_actor_url",
                ],
            }
        ),
    },
    {
        "name": "search_substack_posts",
        "description": (
            "Search Substack globally across newsletter posts, publications, and Substack Notes by keyword "
            "with cursor pagination. Use this tool for topic and keyword discovery across the entire "
            "Substack network (use get_substack_archive to fetch chronological/top posts or full Markdown "
            "from a specific known publication or /p/<slug> URL, or get_substack_leaderboard to browse "
            "official category rankings across all 35 verticals). Parameters: required `query` (1-120 chars), "
            "`content_type` ('all' default for posts + Notes, 'posts' for newsletter articles only, or "
            "'notes' for short-form Substack Notes only), `limit` (integer 1-20, default 10), `cursor` "
            "(optional opaque pagination cursor up to 512 chars copied from `data.next_cursor` of a prior "
            "call; omit for page 1), and `include_body` (boolean, default false; when true, enriches matched "
            "newsletter posts with full cleaned Markdown while Notes already contain full text). Returns "
            "JSON `{tool, data: {mode, query, content_type, include_body, pages_fetched, next_cursor, count, "
            "records[], bulk_actor_url}, _meta}`; missing `query`, invalid `content_type`, or unknown keys "
            "return `isError: true` (`invalid_arguments`), upstream errors return `isError: true` "
            "(`tool_execution_error`), timeouts return `isError: true` (`tool_timeout`), and zero matches "
            "return `count: 0`, `records: []`, `next_cursor: null`. Read-only public API query with zero "
            "state mutation, no API key required, 15 free calls/hour per IP on hosted remote (unlimited local "
            "stdio), ~0.5-1.5s latency (~1.5-5s with `include_body=true`), 25s max timeout. For "
            f"zero-rate-limit paid runs ($0.01 Base/Polygon USDC via x402 v2), call POST {X402_REST_URL}; "
            f"for bulk 500+ result extraction, use {APIFY_ACTOR_URL}."
        ),
        "annotations": {
            "title": "Search Substack Posts, Newsletters & Notes Globally",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": (
                        "Search keyword or phrase across Substack posts, newsletters, and Notes "
                        "(e.g. 'AI agents', 'semiconductors')."
                    ),
                    "minLength": 1,
                    "maxLength": 120,
                },
                "content_type": {
                    "type": "string",
                    "enum": ["all", "posts", "notes"],
                    "description": (
                        "Filter results to 'all' (posts + Notes, default), 'posts' (newsletter essays only), "
                        "or 'notes' (Substack Notes only)."
                    ),
                    "default": "all",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": CAP_SUBSTACK_MAX_ITEMS,
                    "description": (
                        f"Maximum matching records to return per call (integer 1..{CAP_SUBSTACK_MAX_ITEMS}, default 10)."
                    ),
                    "default": 10,
                },
                "cursor": {
                    "type": "string",
                    "description": (
                        "Optional opaque cursor from `data.next_cursor` of a previous search_substack_posts "
                        "call to fetch the next page."
                    ),
                    "default": "",
                    "maxLength": 512,
                },
                "include_body": {
                    "type": "boolean",
                    "description": (
                        "When true, fetches full cleaned Markdown body per matched newsletter post "
                        "(Notes already include full text; default false)."
                    ),
                    "default": False,
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        "outputSchema": _envelope_output_schema(
            {
                "type": "object",
                "properties": {
                    "mode": {"type": "string", "const": "search"},
                    "query": {"type": "string"},
                    "content_type": {"type": "string", "enum": ["all", "posts", "notes"]},
                    "include_body": {"type": "boolean"},
                    "pages_fetched": {"type": "integer"},
                    "next_cursor": {"type": ["string", "null"]},
                    "count": {"type": "integer"},
                    "records": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "recordType": {"type": "string"},
                                "title": {"type": ["string", "null"]},
                                "canonicalUrl": {"type": ["string", "null"]},
                                "publicationDomain": {"type": ["string", "null"]},
                                "author": {"type": ["string", "null"]},
                                "publishedAt": {"type": ["string", "null"]},
                                "reactions": {"type": ["integer", "null"]},
                                "comments": {"type": ["integer", "null"]},
                                "restacks": {"type": ["integer", "null"]},
                                "bodyMarkdown": {"type": ["string", "null"]},
                                "bodyText": {"type": ["string", "null"]},
                            },
                        },
                    },
                    "bulk_actor_url": {"type": "string"},
                },
                "required": [
                    "mode",
                    "query",
                    "content_type",
                    "include_body",
                    "pages_fetched",
                    "next_cursor",
                    "count",
                    "records",
                    "bulk_actor_url",
                ],
            }
        ),
    },
]

MCP_TOOL_NAMES = frozenset(t["name"] for t in MCP_TOOL_DEFINITIONS)


# ---------------------------------------------------------------------------
# Strict MCP argument validation
# ---------------------------------------------------------------------------


def _reject_unknown_keys(arguments: dict[str, Any], allowed: frozenset[str], tool_name: str) -> None:
    extra = sorted(k for k in arguments if k not in allowed)
    if extra:
        raise ValueError(
            f"Unexpected argument(s) for `{tool_name}`: {', '.join(extra)}. "
            f"Allowed keys: {', '.join(sorted(allowed))}."
        )


def _parse_int_strict(
    value: Any, *, default: int, minimum: int, maximum: int, field: str
) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"`{field}` must be an integer between {minimum} and {maximum}.")
    if value < minimum or value > maximum:
        raise ValueError(f"`{field}` must be an integer between {minimum} and {maximum}.")
    return value


def _parse_bool_strict(value: Any, *, default: bool, field: str) -> bool:
    if value is None:
        return default
    if not isinstance(value, bool):
        raise ValueError(f"`{field}` must be a boolean.")
    return value


def _parse_str_strict(
    value: Any, *, default: str = "", min_len: int = 0, max_len: int = 200, field: str
) -> str:
    if value is None:
        text = default
    elif not isinstance(value, str):
        raise ValueError(f"`{field}` must be a string.")
    else:
        text = value.strip()
    if len(text) < min_len or len(text) > max_len:
        if min_len > 0:
            raise ValueError(f"`{field}` must be a string of {min_len}-{max_len} characters.")
        raise ValueError(f"`{field}` must be at most {max_len} characters.")
    return text


def _mcp_jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _mcp_jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


# ---------------------------------------------------------------------------
# Runtime driving both the CLI and MCP 2025-03-26 stdio server
# ---------------------------------------------------------------------------


class SubstackRadarRuntime:
    """Core runtime driving both the CLI and the MCP 2025-03-26 stdio server."""

    def __init__(
        self,
        *,
        fetcher: engine.JsonFetcher | None = None,
        resolver: Callable[..., list[Any]] = socket.getaddrinfo,
        timeout_s: float = DEFAULT_TOOL_TIMEOUT_S,
        transport: str = "stdio",
    ) -> None:
        self.fetcher = fetcher
        self.resolver = resolver
        self.timeout_s = max(1.0, float(timeout_s))
        self.transport = transport

    def get_substack_archive(
        self,
        *,
        publication: Any,
        sort: Any = None,
        limit: Any = None,
        include_body: Any = None,
        max_limit_cap: int = CAP_SUBSTACK_MAX_ITEMS,
    ) -> dict[str, Any]:
        pub = _parse_str_strict(publication, min_len=2, max_len=200, field="publication")
        sort_val = _parse_str_strict(
            sort if sort is not None else "new", default="new", max_len=16, field="sort"
        ).lower()
        if sort_val not in engine.VALID_SORTS:
            raise ValueError("`sort` must be 'new' or 'top'.")
        lim = _parse_int_strict(
            limit, default=10, minimum=1, maximum=max_limit_cap, field="limit"
        )
        inc_body = _parse_bool_strict(include_body, default=False, field="include_body")

        return asyncio.run(
            asyncio.wait_for(
                engine.fetch_substack_archive_async(
                    publication=pub,
                    sort=sort_val,
                    limit=lim,
                    include_body=inc_body,
                    fetcher=self.fetcher,
                    resolver=self.resolver,
                    timeout_s=self.timeout_s,
                ),
                timeout=self.timeout_s,
            )
        )

    def get_substack_leaderboard(
        self,
        *,
        category: Any = None,
        ranking: Any = None,
        limit: Any = None,
        max_limit_cap: int = CAP_SUBSTACK_MAX_ITEMS,
    ) -> dict[str, Any]:
        cat = _parse_str_strict(
            category if category is not None else "technology",
            default="technology",
            max_len=64,
            field="category",
        )
        if not cat:
            cat = "technology"
        rank_val = _parse_str_strict(
            ranking if ranking is not None else "paid", default="paid", max_len=16, field="ranking"
        ).lower()
        if rank_val not in engine.VALID_RANKINGS:
            raise ValueError("`ranking` must be one of: 'paid', 'trending', 'all'.")
        lim = _parse_int_strict(
            limit, default=10, minimum=1, maximum=max_limit_cap, field="limit"
        )

        return asyncio.run(
            asyncio.wait_for(
                engine.fetch_substack_leaderboard_async(
                    category=cat,
                    ranking=rank_val,
                    limit=lim,
                    fetcher=self.fetcher,
                    resolver=self.resolver,
                    timeout_s=self.timeout_s,
                ),
                timeout=self.timeout_s,
            )
        )

    def search_substack_posts(
        self,
        *,
        query: Any,
        content_type: Any = None,
        limit: Any = None,
        cursor: Any = None,
        include_body: Any = None,
        max_limit_cap: int = CAP_SUBSTACK_MAX_ITEMS,
    ) -> dict[str, Any]:
        q = _parse_str_strict(query, min_len=1, max_len=120, field="query")
        ct = _parse_str_strict(
            content_type if content_type is not None else "all",
            default="all",
            max_len=16,
            field="content_type",
        ).lower()
        if ct not in engine.VALID_CONTENT_TYPES:
            raise ValueError("`content_type` must be one of: 'all', 'posts', 'notes'.")
        lim = _parse_int_strict(
            limit, default=10, minimum=1, maximum=max_limit_cap, field="limit"
        )
        cur = _parse_str_strict(
            cursor if cursor is not None else "", default="", max_len=512, field="cursor"
        )
        inc_body = _parse_bool_strict(include_body, default=False, field="include_body")

        return asyncio.run(
            asyncio.wait_for(
                engine.search_substack_posts_async(
                    query=q,
                    content_type=ct,
                    limit=lim,
                    cursor=cur,
                    include_body=inc_body,
                    fetcher=self.fetcher,
                    resolver=self.resolver,
                    timeout_s=self.timeout_s,
                ),
                timeout=self.timeout_s,
            )
        )

    def exec_mcp_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if tool_name == "get_substack_archive":
            _reject_unknown_keys(
                arguments,
                frozenset({"publication", "sort", "limit", "include_body"}),
                tool_name,
            )
            if "publication" not in arguments:
                raise ValueError(
                    "`publication` is required for `get_substack_archive` "
                    "(e.g. 'garymarcus.substack.com' or 'newsletter.pragmaticengineer.com')."
                )
            return self.get_substack_archive(
                publication=arguments.get("publication"),
                sort=arguments.get("sort"),
                limit=arguments.get("limit"),
                include_body=arguments.get("include_body"),
                max_limit_cap=CAP_SUBSTACK_MAX_ITEMS,
            )

        if tool_name == "get_substack_leaderboard":
            _reject_unknown_keys(
                arguments,
                frozenset({"category", "ranking", "limit"}),
                tool_name,
            )
            return self.get_substack_leaderboard(
                category=arguments.get("category"),
                ranking=arguments.get("ranking"),
                limit=arguments.get("limit"),
                max_limit_cap=CAP_SUBSTACK_MAX_ITEMS,
            )

        if tool_name == "search_substack_posts":
            _reject_unknown_keys(
                arguments,
                frozenset({"query", "content_type", "limit", "cursor", "include_body"}),
                tool_name,
            )
            if "query" not in arguments:
                raise ValueError("`query` is required for `search_substack_posts`.")
            return self.search_substack_posts(
                query=arguments.get("query"),
                content_type=arguments.get("content_type"),
                limit=arguments.get("limit"),
                cursor=arguments.get("cursor"),
                include_body=arguments.get("include_body"),
                max_limit_cap=CAP_SUBSTACK_MAX_ITEMS,
            )

        raise KeyError(f"Unknown tool: {tool_name}")

    def handle_mcp_rpc_message(self, msg: Any) -> dict[str, Any] | None:
        """Process one JSON-RPC 2.0 MCP 2025-03-26 message. Returns None for notifications."""
        if not isinstance(msg, dict):
            return _mcp_jsonrpc_error(None, -32600, "Invalid Request: expected JSON object.")

        req_id = msg.get("id")
        has_id = "id" in msg and req_id is not None
        if msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            return _mcp_jsonrpc_error(
                req_id if has_id else None,
                -32600,
                "Invalid Request: missing jsonrpc='2.0' or method.",
            )

        method = msg["method"].strip()
        params = msg.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            return _mcp_jsonrpc_error(
                req_id if has_id else None,
                -32602,
                "Invalid params: expected JSON object.",
            )

        if method == "notifications/initialized" or (
            method.startswith("notifications/") and not has_id
        ):
            return None

        if method == "initialize":
            instructions = (
                f"Substack-Radar Local Stdio MCP Server v{MCP_SERVER_VERSION} by R7Lab: 3 pure-Python "
                "stdlib read-only Substack intelligence tools (get_substack_archive, "
                "get_substack_leaderboard, search_substack_posts) covering publication archives with "
                "optional cleaned Markdown, all 35 official category leaderboards, and global post & "
                f"Note search. Zero API key required. Web: {PUBLIC_BASE_URL} | Remote MCP: "
                f"{REMOTE_MCP_URL} | Paid x402 REST ($0.01 USDC): POST {X402_REST_URL} | "
                f"Bulk Apify Actor: {APIFY_ACTOR_URL}"
            )
            return _mcp_jsonrpc_result(
                req_id,
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {
                        "name": MCP_SERVER_NAME,
                        "version": MCP_SERVER_VERSION,
                    },
                    "instructions": instructions,
                },
            )

        if method == "ping":
            return _mcp_jsonrpc_result(req_id, {})

        if method == "tools/list":
            return _mcp_jsonrpc_result(req_id, {"tools": MCP_TOOL_DEFINITIONS})

        if method == "tools/call":
            tool_name = params.get("name")
            arguments = params.get("arguments")
            if not isinstance(tool_name, str) or not tool_name.strip():
                return _mcp_jsonrpc_error(
                    req_id, -32602, "Invalid params: `name` must be a non-empty string."
                )
            tool_name = tool_name.strip()
            if tool_name not in MCP_TOOL_NAMES:
                return _mcp_jsonrpc_error(req_id, -32602, f"Unknown tool: {tool_name!r}")
            if arguments is None:
                arguments = {}
            if not isinstance(arguments, dict):
                return _mcp_jsonrpc_error(
                    req_id, -32602, "Invalid params: `arguments` must be a JSON object."
                )

            t0 = time.monotonic()
            try:
                data = self.exec_mcp_tool(tool_name, arguments)
            except ValueError as exc:
                err_payload = {
                    "error": "invalid_arguments",
                    "tool": tool_name,
                    "message": str(exc),
                }
                return _mcp_jsonrpc_result(
                    req_id,
                    {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(err_payload, ensure_ascii=False, indent=2),
                            }
                        ],
                        "isError": True,
                    },
                )
            except (TimeoutError, asyncio.TimeoutError):
                err_payload = {
                    "error": "tool_timeout",
                    "tool": tool_name,
                    "message": f"Tool `{tool_name}` exceeded timeout ({self.timeout_s:.0f}s).",
                }
                return _mcp_jsonrpc_result(
                    req_id,
                    {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(err_payload, ensure_ascii=False, indent=2),
                            }
                        ],
                        "isError": True,
                    },
                )
            except Exception as exc:  # noqa: BLE001
                err_payload = {
                    "error": "tool_execution_error",
                    "tool": tool_name,
                    "message": f"{type(exc).__name__}: {exc}",
                }
                return _mcp_jsonrpc_result(
                    req_id,
                    {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(err_payload, ensure_ascii=False, indent=2),
                            }
                        ],
                        "isError": True,
                    },
                )

            elapsed_ms = int(round((time.monotonic() - t0) * 1000))
            meta_footer = {
                "server": f"{MCP_SERVER_NAME}/{MCP_SERVER_VERSION}",
                "tool": tool_name,
                "elapsed_ms": elapsed_ms,
                "web_ui": PUBLIC_BASE_URL,
                "bulk_actor_apify": APIFY_ACTOR_URL,
                "x402_rest_api": X402_REST_URL,
                "open_source_mcp": GITHUB_REPO_URL,
                "transport": self.transport,
            }
            envelope = {
                "tool": tool_name,
                "data": data,
                "_meta": meta_footer,
            }
            return _mcp_jsonrpc_result(
                req_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(envelope, ensure_ascii=False, indent=2),
                        }
                    ],
                    "structuredContent": envelope,
                    "isError": False,
                    "_meta": meta_footer,
                },
            )

        return _mcp_jsonrpc_error(
            req_id if has_id else None, -32601, f"Method not found: {method}"
        )


def run_stdio_mcp(
    stdin: Any = None,
    stdout: Any = None,
    *,
    fetcher: engine.JsonFetcher | None = None,
    resolver: Callable[..., list[Any]] = socket.getaddrinfo,
    timeout_s: float = DEFAULT_TOOL_TIMEOUT_S,
) -> int:
    """Run Substack-Radar as an MCP 2025-03-26 NDJSON stdio server."""
    in_stream = sys.stdin if stdin is None else stdin
    out_stream = sys.stdout if stdout is None else stdout

    runtime = SubstackRadarRuntime(
        fetcher=fetcher,
        resolver=resolver,
        timeout_s=timeout_s,
        transport="stdio",
    )

    def _emit(obj: Any) -> None:
        out_stream.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")
        out_stream.flush()

    try:
        for raw_line in in_stream:
            if isinstance(raw_line, bytes):
                line = raw_line.decode("utf-8", errors="replace").strip()
            else:
                line = str(raw_line).strip()
            if not line:
                continue

            try:
                payload = json.loads(line)
            except json.JSONDecodeError as exc:
                _emit(_mcp_jsonrpc_error(None, -32700, f"Parse error: {exc}"))
                continue

            if isinstance(payload, list):
                if not payload:
                    _emit(_mcp_jsonrpc_error(None, -32600, "Invalid Request: empty batch."))
                    continue
                if len(payload) > MCP_MAX_BATCH_SIZE:
                    _emit(
                        _mcp_jsonrpc_error(
                            None,
                            -32600,
                            f"Invalid Request: batch exceeds {MCP_MAX_BATCH_SIZE} messages.",
                        )
                    )
                    continue
                responses: list[dict[str, Any]] = []
                for item in payload:
                    resp_obj = runtime.handle_mcp_rpc_message(item)
                    if resp_obj is not None:
                        responses.append(resp_obj)
                if responses:
                    _emit(responses)
                continue

            resp_obj = runtime.handle_mcp_rpc_message(payload)
            if resp_obj is not None:
                _emit(resp_obj)
    except (BrokenPipeError, KeyboardInterrupt):
        return 0
    return 0


# ---------------------------------------------------------------------------
# Human-readable CLI Markdown table rendering
# ---------------------------------------------------------------------------


def _md_cell(val: Any, max_len: int = 56) -> str:
    text = "" if val is None else str(val).strip()
    if len(text) > max_len:
        text = text[: max_len - 1].rstrip() + "…"
    return text.replace("|", "\\|").replace("\n", " ") or "—"


def _fmt_date(val: Any) -> str:
    if not val:
        return "—"
    return str(val)[:10]


def render_cli_table(mode: str, data: dict[str, Any]) -> str:
    records = data.get("records") or []
    if mode == "leaderboard":
        title = data.get("leaderboard_title") or f"{data.get('category_name')} ({data.get('ranking')})"
        lines = [
            f"Substack-Radar (leaderboard) | {title} | Returned: {data.get('count', 0)}",
        ]
        if not records:
            lines.append("No publications returned for this category leaderboard.")
            return "\n".join(lines)
        lines.append("| Rank | Publication | Domain | Author | Subscribers | Paid Tier |")
        lines.append("|---:|---|---|---|---|---|")
        for r in records:
            lines.append(
                f"| {r.get('rank', '—')} | {_md_cell(r.get('publicationName'), 32)} | "
                f"{_md_cell(r.get('publicationDomain'), 36)} | {_md_cell(r.get('author'), 24)} | "
                f"{_md_cell(r.get('subscriberTier'), 14)} | {_md_cell(r.get('paidTier'), 28)} |"
            )
        return "\n".join(lines)

    if mode == "search":
        lines = [
            f"Substack-Radar (search) | Query: {data.get('query')!r} | Type: {data.get('content_type')} | "
            f"Returned: {data.get('count', 0)} | Next Cursor: {'yes' if data.get('next_cursor') else 'none'}",
        ]
        if not records:
            lines.append("No Substack posts or Notes matched the query.")
            return "\n".join(lines)
        lines.append("| Type | Date | Reactions | Author | Title / Snippet | URL |")
        lines.append("|---|---|---:|---|---|---|")
        for r in records:
            lines.append(
                f"| {_md_cell(r.get('recordType'), 8)} | {_fmt_date(r.get('publishedAt'))} | "
                f"{r.get('reactions') if r.get('reactions') is not None else 0} | "
                f"{_md_cell(r.get('author'), 22)} | {_md_cell(r.get('title'), 46)} | "
                f"{_md_cell(r.get('canonicalUrl'), 48)} |"
            )
        return "\n".join(lines)

    # archive
    lines = [
        f"Substack-Radar (archive) | Publication: {data.get('publication')} | Sort: {data.get('sort')} | "
        f"Body: {data.get('include_body')} | Returned: {data.get('count', 0)}",
    ]
    if not records:
        lines.append("No archive posts returned.")
        return "\n".join(lines)
    lines.append("| Date | Paywall | Words | Reactions | Title | URL |")
    lines.append("|---|---|---:|---:|---|---|")
    for r in records:
        paywall = "paid" if r.get("isPaywalled") else "free"
        words = r.get("wordCount") if r.get("wordCount") is not None else "—"
        lines.append(
            f"| {_fmt_date(r.get('publishedAt'))} | {paywall} | {words} | "
            f"{r.get('reactions') if r.get('reactions') is not None else 0} | "
            f"{_md_cell(r.get('title'), 48)} | {_md_cell(r.get('canonicalUrl'), 48)} |"
        )
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="substack-radar",
        description=(
            "Zero-key Substack newsletter archive, cleaned Markdown, 35-category leaderboards "
            "& global post/Note search — pure Python stdlib CLI & MCP 2025-03-26 Server."
        ),
    )
    parser.add_argument(
        "--stdio",
        action="store_true",
        help="Run as an MCP 2025-03-26 NDJSON stdio server.",
    )
    parser.add_argument(
        "--mode",
        choices=["archive", "leaderboard", "search"],
        default="leaderboard",
        help="CLI mode: archive, leaderboard (default), or search.",
    )
    parser.add_argument(
        "--publication",
        default="",
        help="Substack subdomain, custom domain, @handle, or /p/<slug> URL for --mode archive.",
    )
    parser.add_argument(
        "--sort",
        choices=["new", "top"],
        default="new",
        help="Archive sort order for --mode archive: new (default) or top.",
    )
    parser.add_argument(
        "--category",
        default="technology",
        help="Substack category slug, name, or alias across all 35 categories for --mode leaderboard.",
    )
    parser.add_argument(
        "--ranking",
        choices=["paid", "trending", "all"],
        default="paid",
        help="Leaderboard ranking type for --mode leaderboard: paid (default), trending, or all.",
    )
    parser.add_argument(
        "--query",
        default="",
        help="Search keyword or phrase for --mode search.",
    )
    parser.add_argument(
        "--content-type",
        choices=["all", "posts", "notes"],
        default="all",
        help="Content filter for --mode search: all (default), posts, or notes.",
    )
    parser.add_argument(
        "--cursor",
        default="",
        help="Opaque pagination cursor from data.next_cursor for --mode search.",
    )
    parser.add_argument(
        "--include-body",
        action="store_true",
        help="Fetch full cleaned Markdown (bodyMarkdown) and plain text (bodyText) per post.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        help="Maximum items to return (default: 10, CLI max: 100).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TOOL_TIMEOUT_S,
        help="Maximum request timeout in seconds (default: 25).",
    )
    parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Emit structured JSON output instead of a formatted Markdown table.",
    )
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Emit compact single-line JSON (implies --json).",
    )
    return parser


def main(
    argv: list[str] | None = None,
    *,
    fetcher: engine.JsonFetcher | None = None,
    resolver: Callable[..., list[Any]] = socket.getaddrinfo,
    stdout: Any = None,
    stderr: Any = None,
) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    parser = _build_parser()
    args = parser.parse_args(raw_argv)
    out = sys.stdout if stdout is None else stdout
    err = sys.stderr if stderr is None else stderr

    if args.stdio:
        return run_stdio_mcp(
            fetcher=fetcher,
            resolver=resolver,
            timeout_s=args.timeout,
        )

    runtime = SubstackRadarRuntime(
        fetcher=fetcher,
        resolver=resolver,
        timeout_s=args.timeout,
        transport="cli",
    )

    try:
        if args.mode == "archive":
            data = runtime.get_substack_archive(
                publication=args.publication,
                sort=args.sort,
                limit=args.limit,
                include_body=args.include_body,
                max_limit_cap=100,
            )
        elif args.mode == "search":
            data = runtime.search_substack_posts(
                query=args.query,
                content_type=args.content_type,
                limit=args.limit,
                cursor=args.cursor,
                include_body=args.include_body,
                max_limit_cap=100,
            )
        else:
            data = runtime.get_substack_leaderboard(
                category=args.category,
                ranking=args.ranking,
                limit=args.limit,
                max_limit_cap=100,
            )
    except ValueError as exc:
        err.write(f"Error: {exc}\n")
        return 2
    except (TimeoutError, asyncio.TimeoutError):
        err.write(f"Error: Request timed out after {args.timeout:.0f}s.\n")
        return 1
    except Exception as exc:  # noqa: BLE001
        err.write(f"Error: {type(exc).__name__}: {exc}\n")
        return 1

    if args.json_output or args.compact:
        indent = None if args.compact else 2
        out.write(json.dumps(data, indent=indent, ensure_ascii=False) + "\n")
    else:
        out.write(render_cli_table(args.mode, data) + "\n")
    return 0


def main_stdio(argv: list[str] | None = None) -> int:
    """Entrypoint for `substack-radar-mcp` console script."""
    raw_args = list(sys.argv[1:] if argv is None else argv)
    if "--stdio" not in raw_args:
        raw_args = ["--stdio", *raw_args]
    return main(raw_args)


if __name__ == "__main__":
    sys.exit(main())
