"""Deterministic offline unit tests for Substack-Radar engine, CLI & MCP 2025-03-26 stdio server."""

from __future__ import annotations

import io
import json
import socket
import time
from typing import Any
import unittest

import substack_engine as engine
import substack_radar as radar


def _public_resolver(host: str, port: int, type: int = 0) -> list[Any]:  # noqa: A002
    if host.startswith("private.") or host == "evil-internal.example.com":
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", port))]
    if host.startswith("loopback."):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]
    if host.startswith("ipv6mapped."):
        return [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::ffff:127.0.0.1", port, 0, 0))]
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("104.21.10.20", port))]


SAMPLE_ARCHIVE_POSTS: list[dict[str, Any]] = [
    {
        "id": 1001,
        "slug": "ai-reliability-2026",
        "title": "AI Reliability in 2026",
        "subtitle": "Why verification matters",
        "canonical_url": "https://garymarcus.substack.com/p/ai-reliability-2026",
        "publication_id": 42,
        "post_date": "2026-12-20T14:00:00.000Z",
        "updated_at": "2026-12-20T15:00:00.000Z",
        "audience": "everyone",
        "wordcount": 1450,
        "reaction_count": 320,
        "comment_count": 48,
        "restacks": 65,
        "language": "en",
        "truncated_body_text": "Verification beats scaling alone.",
        "postTags": [{"name": "AI", "hidden": False}, {"name": "internal", "hidden": True}],
        "publishedBylines": [
            {
                "name": "Gary Marcus",
                "handle": "garymarcus",
                "bio": "Scientist and author",
                "publicationUsers": [
                    {
                        "publication": {
                            "id": 42,
                            "name": "Marcus on AI",
                            "subdomain": "garymarcus",
                            "language": "en",
                        }
                    }
                ],
            }
        ],
    },
    {
        "id": 1002,
        "slug": "paid-deep-dive",
        "title": "Subscriber Deep Dive",
        "subtitle": "Benchmarks and proofs",
        "canonical_url": "https://garymarcus.substack.com/p/paid-deep-dive",
        "publication_id": 42,
        "post_date": "2026-12-18T10:00:00.000Z",
        "audience": "only_paid",
        "wordcount": 2100,
        "reaction_count": 190,
        "comment_count": 22,
        "restacks": 15,
        "postTags": [{"name": "Benchmarks", "hidden": False}],
        "publishedBylines": [{"name": "Gary Marcus", "handle": "garymarcus"}],
    },
]

SAMPLE_DETAIL_HTML = """
<div>
  <h2>Key Takeaways</h2>
  <p>Always test <strong>neurosymbolic</strong> systems with <em>strict</em> <code>evals</code> and <a href="https://example.org/paper">the paper</a>.</p>
  <div class="subscription-widget-wrap"><form><button>Subscribe now</button></form></div>
  <blockquote><p>Measure twice, deploy once.</p></blockquote>
  <ul>
    <li>First point<ul><li>Nested detail</li></ul></li>
    <li>Second point</li>
  </ul>
  <pre><code>def ok():\n    return True</code></pre>
  <table><tr><th>Metric</th><th>Score</th></tr><tr><td>Accuracy</td><td>99.2%</td></tr></table>
  <figure><img src="https://cdn.example.org/chart.png" alt="Chart" /><figcaption>Latency distribution</figcaption></figure>
  <script>alert('xss')</script>
</div>
"""

SAMPLE_LEADERBOARD_PAGE = {
    "title": "Bestsellers in Technology",
    "more": False,
    "items": [
        {
            "publication": {
                "id": 6349492,
                "name": "SemiAnalysis",
                "subdomain": "semianalysis",
                "custom_domain": "newsletter.semianalysis.com",
                "custom_domain_optional": False,
                "hero_text": "Semiconductors and AI infrastructure.",
                "author_name": "Dylan Patel",
                "author_handle": "semianalysis",
                "author_bestseller_tier": 10000,
                "rankingDetail": "Tens of thousands of paid subscribers",
                "rankingDetailOrderOfMagnitude": 10000,
                "freeSubscriberCountOrderOfMagnitude": "345K+",
                "rankingDetailFreeIncludedOrderOfMagnitude": 100000,
                "payments_state": "enabled",
                "podcast_enabled": False,
                "language": "en",
            }
        },
        {
            "publication": {
                "id": 1373231,
                "name": "Pragmatic Engineer",
                "subdomain": "pragmaticengineer",
                "custom_domain": "newsletter.pragmaticengineer.com",
                "custom_domain_optional": False,
                "hero_text": "Big Tech and startups engineering.",
                "author_name": "Gergely Orosz",
                "author_handle": "gergelyorosz",
                "author_bestseller_tier": 10000,
                "rankingDetail": "Tens of thousands of paid subscribers",
                "freeSubscriberCountOrderOfMagnitude": "800K+",
                "payments_state": "enabled",
                "podcast_enabled": True,
                "language": "en",
            }
        },
    ],
}

SAMPLE_SEARCH_PAGE = {
    "nextCursor": "cur-page-2",
    "items": [
        {
            "entity_key": "p-1001",
            "type": "post",
            "publication": {
                "id": 42,
                "name": "Marcus on AI",
                "subdomain": "garymarcus",
                "language": "en",
            },
            "post": SAMPLE_ARCHIVE_POSTS[0],
        },
        {
            "entity_key": "c-5555",
            "type": "comment",
            "publication": {"id": 99, "name": "AI Notes", "subdomain": "ainotes", "language": "en"},
            "comment": {
                "id": 5555,
                "name": "Jane Researcher",
                "handle": "janeresearch",
                "body": "AI agents work best with strict tool schemas and deterministic error codes.",
                "date": "2026-12-24T12:00:00.000Z",
                "reaction_count": 44,
                "children_count": 7,
                "restacks": 9,
            },
            "context": {"timestamp": "2026-12-24T12:00:00.000Z", "users": []},
        },
    ],
}


def _mock_fetcher(url: str, params: dict[str, Any] | None, timeout_s: float) -> Any:
    if url == "https://garymarcus.substack.com/api/v1/archive":
        return SAMPLE_ARCHIVE_POSTS
    if url == "https://garymarcus.substack.com/api/v1/posts/ai-reliability-2026":
        return {**SAMPLE_ARCHIVE_POSTS[0], "body_html": SAMPLE_DETAIL_HTML}
    if url == "https://garymarcus.substack.com/api/v1/posts/paid-deep-dive":
        return {**SAMPLE_ARCHIVE_POSTS[1], "body_html": "<p>Paid excerpt only.</p>"}
    if url == "https://empty.substack.com/api/v1/archive":
        return []
    if url == "https://substack.com/api/v1/category/leaderboard/4/paid":
        return SAMPLE_LEADERBOARD_PAGE
    if url == "https://substack.com/api/v1/category/leaderboard/153/trending":
        return {
            "title": "Rising in Finance",
            "more": False,
            "items": [SAMPLE_LEADERBOARD_PAGE["items"][0]],
        }
    if url == "https://substack.com/api/v1/categories":
        return engine.FALLBACK_CATEGORIES
    if url == "https://substack.com/api/v1/top/search":
        if params and params.get("query") == "nothing-matches-xyz":
            return {"items": [], "nextCursor": None}
        if params and params.get("cursor") == "cur-page-2":
            return {"items": [], "nextCursor": None}
        return SAMPLE_SEARCH_PAGE
    raise RuntimeError(f"Unexpected mocked URL: {url} params={params}")


class TestTargetAndSsrf(unittest.TestCase):
    def test_parse_publication_target_variants(self) -> None:
        t1 = engine.parse_publication_target("garymarcus.substack.com")
        self.assertIsNotNone(t1)
        assert t1 is not None
        self.assertEqual(t1.domain, "garymarcus.substack.com")
        self.assertIsNone(t1.post_slug)

        t2 = engine.parse_publication_target("@garymarcus")
        assert t2 is not None
        self.assertEqual(t2.domain, "garymarcus.substack.com")

        t3 = engine.parse_publication_target("https://substack.com/@garymarcus")
        assert t3 is not None
        self.assertEqual(t3.domain, "garymarcus.substack.com")

        t4 = engine.parse_publication_target("https://newsletter.pragmaticengineer.com/p/some-post-slug")
        assert t4 is not None
        self.assertEqual(t4.domain, "newsletter.pragmaticengineer.com")
        self.assertEqual(t4.post_slug, "some-post-slug")

        t5 = engine.parse_publication_target("garymarcus")
        assert t5 is not None
        self.assertEqual(t5.domain, "garymarcus.substack.com")

    def test_parse_publication_target_rejects_blocked(self) -> None:
        for bad in [
            "",
            "localhost",
            "http://127.0.0.1/secret",
            "http://169.254.169.254/latest/meta-data",
            "http://[::1]/admin",
            "https://foo.internal/p/test",
            "https://user:pass@garymarcus.substack.com",
            "https://garymarcus.substack.com:8443/p/test",
            "ftp://garymarcus.substack.com/p/test",
            "https://substack.com/home",
        ]:
            self.assertIsNone(engine.parse_publication_target(bad), f"Expected None for {bad!r}")

    def test_validate_public_url_ssrf_blocks_private_dns(self) -> None:
        norm, host = engine.validate_public_url("https://garymarcus.substack.com/api/v1/archive", _public_resolver)
        self.assertEqual(host, "garymarcus.substack.com")
        self.assertTrue(norm.startswith("https://garymarcus.substack.com"))

        for bad_url in [
            "http://127.0.0.1/api",
            "https://localhost/api",
            "https://internal.local/api",
            "https://private.example.com/api",
            "https://loopback.example.com/api",
            "https://ipv6mapped.example.com/api",
            "https://evil-internal.example.com/api",
            "https://garymarcus.substack.com:8080/api",
            "file:///etc/passwd",
        ]:
            with self.assertRaises(ValueError, msg=f"Expected ValueError for {bad_url!r}"):
                engine.validate_public_url(bad_url, _public_resolver)


class TestHtmlToMarkdownStdlib(unittest.TestCase):
    def test_clean_markdown_and_noise_stripping(self) -> None:
        md, text, words = engine.html_to_markdown_and_text(SAMPLE_DETAIL_HTML)
        self.assertIsNotNone(md)
        self.assertIsNotNone(text)
        assert md is not None and text is not None
        self.assertIn("## Key Takeaways", md)
        self.assertIn("**neurosymbolic**", md)
        self.assertIn("*strict*", md)
        self.assertIn("`evals`", md)
        self.assertIn("[the paper](https://example.org/paper)", md)
        self.assertIn("> Measure twice, deploy once.", md)
        self.assertIn("- First point", md)
        self.assertIn("  - Nested detail", md)
        self.assertIn("```\ndef ok():\n    return True\n```", md)
        self.assertIn("| Metric | Score |", md)
        self.assertIn("![Chart](https://cdn.example.org/chart.png)", md)
        self.assertIn("*Latency distribution*", md)
        self.assertNotIn("Subscribe now", md)
        self.assertNotIn("alert('xss')", md)
        self.assertNotIn("Subscribe now", text)
        self.assertNotIn("alert('xss')", text)
        self.assertGreater(words, 10)

    def test_empty_html_returns_none(self) -> None:
        self.assertEqual(engine.html_to_markdown_and_text(""), (None, None, 0))
        self.assertEqual(engine.html_to_markdown_and_text(None), (None, None, 0))


class TestCategoryResolution(unittest.TestCase):
    def test_all_35_categories_and_aliases(self) -> None:
        self.assertEqual(len(engine.FALLBACK_CATEGORIES), 35)
        self.assertEqual(engine.resolve_category("ai", engine.FALLBACK_CATEGORIES)["slug"], "technology")
        self.assertEqual(engine.resolve_category("investing", engine.FALLBACK_CATEGORIES)["slug"], "finance")
        self.assertEqual(engine.resolve_category("web3", engine.FALLBACK_CATEGORIES)["slug"], "crypto")
        self.assertEqual(engine.resolve_category("politics", engine.FALLBACK_CATEGORIES)["slug"], "us-politics")
        with self.assertRaises(ValueError):
            engine.resolve_category("definitely-not-a-category-999", engine.FALLBACK_CATEGORIES)


class TestMcpStdioAndTools(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = radar.SubstackRadarRuntime(
            fetcher=_mock_fetcher,
            resolver=_public_resolver,
            timeout_s=10.0,
            transport="stdio",
        )

    def test_tool_definitions_grade_a_metadata(self) -> None:
        resp = self.runtime.handle_mcp_rpc_message(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
        )
        assert resp is not None
        tools = resp["result"]["tools"]
        self.assertEqual(
            [t["name"] for t in tools],
            ["get_substack_archive", "get_substack_leaderboard", "search_substack_posts"],
        )
        for tool in tools:
            ann = tool["annotations"]
            self.assertTrue(ann["readOnlyHint"])
            self.assertFalse(ann["destructiveHint"])
            self.assertTrue(ann["idempotentHint"])
            self.assertTrue(ann["openWorldHint"])
            self.assertEqual(tool["inputSchema"]["additionalProperties"], False)
            self.assertIn("outputSchema", tool)
            self.assertIn("https://apify.com/r7lab/substack-newsletter-scraper", tool["description"])
            self.assertIn("https://r7ai.xyz/mcp/v1/substack", tool["description"])

    def test_initialize_and_ping_and_notification(self) -> None:
        init = self.runtime.handle_mcp_rpc_message(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
        )
        assert init is not None
        self.assertEqual(init["result"]["protocolVersion"], "2025-03-26")
        self.assertEqual(init["result"]["serverInfo"]["name"], "substack-radar")
        self.assertEqual(init["result"]["serverInfo"]["version"], "1.0.0")

        notif = self.runtime.handle_mcp_rpc_message(
            {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}
        )
        self.assertIsNone(notif)

        ping = self.runtime.handle_mcp_rpc_message(
            {"jsonrpc": "2.0", "id": 2, "method": "ping", "params": {}}
        )
        assert ping is not None
        self.assertEqual(ping["result"], {})

    def test_get_substack_archive_and_direct_post(self) -> None:
        resp = self.runtime.handle_mcp_rpc_message(
            {
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {
                    "name": "get_substack_archive",
                    "arguments": {
                        "publication": "garymarcus.substack.com",
                        "sort": "new",
                        "limit": 2,
                        "include_body": True,
                    },
                },
            }
        )
        assert resp is not None
        result = resp["result"]
        self.assertFalse(result["isError"])
        sc = result["structuredContent"]
        self.assertEqual(sc["tool"], "get_substack_archive")
        self.assertEqual(sc["data"]["mode"], "archive")
        self.assertEqual(sc["data"]["count"], 2)
        self.assertTrue(sc["data"]["include_body"])
        self.assertIn("## Key Takeaways", sc["data"]["records"][0]["bodyMarkdown"])
        self.assertFalse(sc["data"]["records"][0]["isPaywalled"])
        self.assertTrue(sc["data"]["records"][1]["isPaywalled"])
        self.assertEqual(sc["data"]["records"][0]["tags"], ["AI"])
        self.assertEqual(json.loads(result["content"][0]["text"]), sc)

        # Direct /p/<slug> URL auto-enables include_body
        direct = self.runtime.handle_mcp_rpc_message(
            {
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {
                    "name": "get_substack_archive",
                    "arguments": {
                        "publication": "https://garymarcus.substack.com/p/ai-reliability-2026",
                        "include_body": False,
                    },
                },
            }
        )
        assert direct is not None
        dsc = direct["result"]["structuredContent"]
        self.assertEqual(dsc["data"]["count"], 1)
        self.assertTrue(dsc["data"]["include_body"])
        self.assertIn("## Key Takeaways", dsc["data"]["records"][0]["bodyMarkdown"])

    def test_get_substack_leaderboard(self) -> None:
        resp = self.runtime.handle_mcp_rpc_message(
            {
                "jsonrpc": "2.0",
                "id": 12,
                "method": "tools/call",
                "params": {
                    "name": "get_substack_leaderboard",
                    "arguments": {"category": "ai", "ranking": "paid", "limit": 2},
                },
            }
        )
        assert resp is not None
        sc = resp["result"]["structuredContent"]
        self.assertFalse(resp["result"]["isError"])
        self.assertEqual(sc["data"]["mode"], "leaderboard")
        self.assertEqual(sc["data"]["category"], "technology")
        self.assertEqual(sc["data"]["category_name"], "Technology")
        self.assertEqual(sc["data"]["count"], 2)
        self.assertEqual(sc["data"]["records"][0]["publicationDomain"], "newsletter.semianalysis.com")
        self.assertEqual(sc["data"]["records"][0]["rank"], 1)

    def test_search_substack_posts_filtering_and_empty(self) -> None:
        all_resp = self.runtime.handle_mcp_rpc_message(
            {
                "jsonrpc": "2.0",
                "id": 13,
                "method": "tools/call",
                "params": {
                    "name": "search_substack_posts",
                    "arguments": {"query": "AI agents", "content_type": "all", "limit": 2},
                },
            }
        )
        assert all_resp is not None
        sc = all_resp["result"]["structuredContent"]
        self.assertEqual(sc["data"]["mode"], "search")
        self.assertEqual(sc["data"]["count"], 2)
        self.assertEqual(sc["data"]["next_cursor"], "cur-page-2")
        self.assertEqual([r["recordType"] for r in sc["data"]["records"]], ["post", "note"])

        notes_only = self.runtime.handle_mcp_rpc_message(
            {
                "jsonrpc": "2.0",
                "id": 14,
                "method": "tools/call",
                "params": {
                    "name": "search_substack_posts",
                    "arguments": {"query": "AI agents", "content_type": "notes", "limit": 5},
                },
            }
        )
        assert notes_only is not None
        nsc = notes_only["result"]["structuredContent"]
        self.assertEqual(nsc["data"]["count"], 1)
        self.assertEqual(nsc["data"]["records"][0]["recordType"], "note")

        empty_resp = self.runtime.handle_mcp_rpc_message(
            {
                "jsonrpc": "2.0",
                "id": 15,
                "method": "tools/call",
                "params": {
                    "name": "search_substack_posts",
                    "arguments": {"query": "nothing-matches-xyz"},
                },
            }
        )
        assert empty_resp is not None
        esc = empty_resp["result"]["structuredContent"]
        self.assertEqual(esc["data"]["count"], 0)
        self.assertEqual(esc["data"]["records"], [])
        self.assertIsNone(esc["data"]["next_cursor"])

    def test_error_modes_validation_ssrf_and_timeout(self) -> None:
        invalid_cases = [
            ("get_substack_archive", {}),
            ("get_substack_archive", {"publication": "http://127.0.0.1/secret"}),
            ("get_substack_archive", {"publication": "evil-internal.example.com"}),
            ("get_substack_archive", {"publication": "garymarcus.substack.com", "bogus": 1}),
            ("get_substack_archive", {"publication": "garymarcus.substack.com", "limit": True}),
            ("get_substack_archive", {"publication": "garymarcus.substack.com", "limit": 25}),
            ("get_substack_leaderboard", {"category": "not-real-cat"}),
            ("get_substack_leaderboard", {"ranking": "invalid"}),
            ("search_substack_posts", {}),
            ("search_substack_posts", {"query": "ai", "content_type": "videos"}),
        ]
        for idx, (tool_name, args) in enumerate(invalid_cases, start=100):
            resp = self.runtime.handle_mcp_rpc_message(
                {
                    "jsonrpc": "2.0",
                    "id": idx,
                    "method": "tools/call",
                    "params": {"name": tool_name, "arguments": args},
                }
            )
            assert resp is not None
            self.assertTrue(resp["result"]["isError"], f"Expected isError for {tool_name} {args}")
            payload = json.loads(resp["result"]["content"][0]["text"])
            self.assertEqual(payload["error"], "invalid_arguments")

        # Timeout error mode
        def _slow_fetcher(url: str, params: dict[str, Any] | None, timeout_s: float) -> Any:
            time.sleep(1.5)
            return SAMPLE_LEADERBOARD_PAGE

        slow_rt = radar.SubstackRadarRuntime(
            fetcher=_slow_fetcher,
            resolver=_public_resolver,
            timeout_s=1.0,
            transport="stdio",
        )
        slow_rt.timeout_s = 0.05
        t_resp = slow_rt.handle_mcp_rpc_message(
            {
                "jsonrpc": "2.0",
                "id": 200,
                "method": "tools/call",
                "params": {"name": "get_substack_leaderboard", "arguments": {"category": "technology"}},
            }
        )
        assert t_resp is not None
        self.assertTrue(t_resp["result"]["isError"])
        t_payload = json.loads(t_resp["result"]["content"][0]["text"])
        self.assertEqual(t_payload["error"], "tool_timeout")

        # Upstream execution error mode
        def _failing_fetcher(url: str, params: dict[str, Any] | None, timeout_s: float) -> Any:
            raise RuntimeError("Substack HTTP 503")

        fail_rt = radar.SubstackRadarRuntime(
            fetcher=_failing_fetcher,
            resolver=_public_resolver,
            timeout_s=5.0,
            transport="stdio",
        )
        f_resp = fail_rt.handle_mcp_rpc_message(
            {
                "jsonrpc": "2.0",
                "id": 201,
                "method": "tools/call",
                "params": {"name": "get_substack_leaderboard", "arguments": {"category": "technology"}},
            }
        )
        assert f_resp is not None
        self.assertTrue(f_resp["result"]["isError"])
        f_payload = json.loads(f_resp["result"]["content"][0]["text"])
        self.assertEqual(f_payload["error"], "tool_execution_error")

    def test_stdio_ndjson_loop(self) -> None:
        requests = [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "get_substack_leaderboard",
                        "arguments": {"category": "technology", "limit": 1},
                    },
                }
            ),
            "{not valid json",
        ]
        stdin_buf = io.StringIO("\n".join(requests) + "\n")
        stdout_buf = io.StringIO()
        rc = radar.run_stdio_mcp(
            stdin=stdin_buf,
            stdout=stdout_buf,
            fetcher=_mock_fetcher,
            resolver=_public_resolver,
        )
        self.assertEqual(rc, 0)
        lines = [json.loads(line) for line in stdout_buf.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(lines), 4)
        self.assertEqual(lines[0]["id"], 1)
        self.assertEqual(len(lines[1]["result"]["tools"]), 3)
        self.assertEqual(lines[2]["result"]["structuredContent"]["data"]["count"], 1)
        self.assertEqual(lines[3]["error"]["code"], -32700)

    def test_cli_modes_json_and_table(self) -> None:
        for argv, expected_substr in [
            (["--mode", "archive", "--publication", "garymarcus.substack.com", "--limit", "2"], "AI Reliability in 2026"),
            (["--mode", "leaderboard", "--category", "finance", "--ranking", "trending", "--limit", "1"], "SemiAnalysis"),
            (["--mode", "search", "--query", "AI agents", "--limit", "2", "--json"], '"next_cursor": "cur-page-2"'),
        ]:
            out = io.StringIO()
            err = io.StringIO()
            rc = radar.main(
                argv,
                fetcher=_mock_fetcher,
                resolver=_public_resolver,
                stdout=out,
                stderr=err,
            )
            self.assertEqual(rc, 0, err.getvalue())
            self.assertIn(expected_substr, out.getvalue())

        # Invalid CLI argument returns exit code 2
        out = io.StringIO()
        err = io.StringIO()
        rc = radar.main(
            ["--mode", "archive", "--publication", "http://127.0.0.1"],
            fetcher=_mock_fetcher,
            resolver=_public_resolver,
            stdout=out,
            stderr=err,
        )
        self.assertEqual(rc, 2)
        self.assertIn("Error:", err.getvalue())


if __name__ == "__main__":
    unittest.main()
