"""Pure Python stdlib Substack intelligence engine (zero external dependencies).

Provides SSRF-hardened `urllib.request` fetching with a transparent User-Agent
(`R7Lab-Substack-Radar/1.0.0 (+https://r7ai.xyz/substack)`), pure-stdlib HTML to
Markdown conversion (`html.parser`), and normalized structured extractors for:

  1. Publication archives & single `/p/<slug>` essays (`*.substack.com` & custom domains)
  2. All 35 official Substack category leaderboards (`paid`, `trending`, `all`)
  3. Global Substack post & Note search with opaque cursor pagination
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html.parser import HTMLParser
import ipaddress
import json
import re
import socket
import time
from typing import Any, Callable
import urllib.error
from urllib.parse import quote, urlencode, urlparse
import urllib.request

USER_AGENT = "R7Lab-Substack-Radar/1.0.0 (+https://r7ai.xyz/substack)"

PUBLIC_BASE_URL = "https://r7ai.xyz/substack"
REMOTE_MCP_URL = "https://r7ai.xyz/substack/api/mcp"
X402_REST_URL = "https://r7ai.xyz/mcp/v1/substack"
APIFY_ACTOR_URL = "https://apify.com/r7lab/substack-newsletter-scraper"
GITHUB_REPO_URL = "https://github.com/R7lab/substack-radar"

VALID_SORTS = ("new", "top")
VALID_RANKINGS = ("paid", "trending", "all")
VALID_CONTENT_TYPES = ("all", "posts", "notes")

ARCHIVE_PAGE_LIMIT = 25

# Verified live snapshot of all 35 official Substack categories (fallback if /api/v1/categories fails)
FALLBACK_CATEGORIES: list[dict[str, Any]] = [
    {"id": 96, "slug": "culture", "canonical_name": "culture", "name": "Culture"},
    {"id": 4, "slug": "technology", "canonical_name": "technology", "name": "Technology"},
    {"id": 62, "slug": "business", "canonical_name": "business", "name": "Business"},
    {"id": 76739, "slug": "us-politics", "canonical_name": "us-politics", "name": "U.S. Politics"},
    {"id": 153, "slug": "finance", "canonical_name": "finance", "name": "Finance"},
    {"id": 13645, "slug": "food", "canonical_name": "food", "name": "Food & Drink"},
    {"id": "podcast", "slug": "podcast", "canonical_name": "podcast", "name": "Podcasts"},
    {"id": 94, "slug": "sports", "canonical_name": "sports", "name": "Sports"},
    {"id": 15417, "slug": "art", "canonical_name": "art", "name": "Art & Illustration"},
    {"id": 76740, "slug": "world-politics", "canonical_name": "world-politics", "name": "World Politics"},
    {"id": 76741, "slug": "health-politics", "canonical_name": "health-politics", "name": "Health Politics"},
    {"id": 103, "slug": "news", "canonical_name": "news", "name": "News"},
    {"id": 49715, "slug": "fashion", "canonical_name": "fashion", "name": "Fashion"},
    {"id": 11, "slug": "music", "canonical_name": "music", "name": "Music"},
    {"id": 223, "slug": "faith", "canonical_name": "faith", "name": "Faith & Spirituality"},
    {"id": 15414, "slug": "climate", "canonical_name": "climate", "name": "Climate & Environment"},
    {"id": 134, "slug": "science", "canonical_name": "science", "name": "Science"},
    {"id": 339, "slug": "literature", "canonical_name": "literature", "name": "Literature"},
    {"id": 284, "slug": "fiction", "canonical_name": "fiction", "name": "Fiction"},
    {"id": 355, "slug": "health", "canonical_name": "health", "name": "Health & Wellness"},
    {"id": 61, "slug": "design", "canonical_name": "design", "name": "Design"},
    {"id": 109, "slug": "travel", "canonical_name": "travel", "name": "Travel"},
    {"id": 1796, "slug": "parenting", "canonical_name": "parenting", "name": "Parenting"},
    {"id": 114, "slug": "philosophy", "canonical_name": "philosophy", "name": "Philosophy"},
    {"id": 387, "slug": "comics", "canonical_name": "comics", "name": "Comics"},
    {"id": 51282, "slug": "international", "canonical_name": "international", "name": "International"},
    {"id": 118, "slug": "crypto", "canonical_name": "crypto", "name": "Crypto"},
    {"id": 18, "slug": "history", "canonical_name": "history", "name": "History"},
    {"id": 49692, "slug": "humor", "canonical_name": "humor", "name": "Humor"},
    {"id": 34, "slug": "education", "canonical_name": "education", "name": "Education"},
    {"id": 76782, "slug": "film-and-tv", "canonical_name": "film-and-tv", "name": "Film & TV"},
    {"id": 76866, "slug": "home-garden", "canonical_name": "home-garden", "name": "Home & Garden"},
    {"id": 76863, "slug": "games", "canonical_name": "games", "name": "Games"},
    {"id": 77148, "slug": "beauty", "canonical_name": "beauty", "name": "Beauty"},
    {"id": 76747, "slug": "photography", "canonical_name": "photography", "name": "Photography"},
]

CATEGORY_ALIASES: dict[str, str] = {
    "tech": "technology",
    "ai": "technology",
    "software": "technology",
    "politics": "us-politics",
    "us politics": "us-politics",
    "u.s. politics": "us-politics",
    "podcasts": "podcast",
    "food & drink": "food",
    "food and drink": "food",
    "wellness": "health",
    "health & wellness": "health",
    "health and wellness": "health",
    "environment": "climate",
    "climate & environment": "climate",
    "art & illustration": "art",
    "faith & spirituality": "faith",
    "spirituality": "faith",
    "film": "film-and-tv",
    "tv": "film-and-tv",
    "film & tv": "film-and-tv",
    "movies": "film-and-tv",
    "home & garden": "home-garden",
    "home and garden": "home-garden",
    "gaming": "games",
    "web3": "crypto",
    "bitcoin": "crypto",
    "investing": "finance",
    "markets": "finance",
    "books": "literature",
    "comedy": "humor",
}

NOISE_TAGS = frozenset(
    {
        "script",
        "style",
        "noscript",
        "svg",
        "button",
        "form",
        "input",
        "select",
        "textarea",
    }
)

NOISE_CLASS_FRAGMENTS = (
    "subscription-widget",
    "subscribe-widget",
    "captioned-button-wrap",
    "button-wrapper",
    "paywall-jump",
    "paywall",
    "share-dialog",
    "post-ufi",
    "image-link-expand",
    "pencraft-button",
)

VOID_HTML_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)

BLOCK_HTML_TAGS = frozenset(
    {
        "p",
        "div",
        "section",
        "article",
        "header",
        "footer",
        "main",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "ul",
        "ol",
        "blockquote",
        "pre",
        "hr",
        "figure",
        "table",
    }
)

HOST_CHARSET_RE = re.compile(r"^[a-z0-9.-]+$")
HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"
)
IP_LITERAL_RE = re.compile(r"^(?:\d{1,3}\.){3}\d{1,3}$|^[0-9a-f:]+$", re.IGNORECASE)
HOST_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
HANDLE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
POST_PATH_RE = re.compile(r"^/p/([A-Za-z0-9._~%-]+)")
AT_PATH_RE = re.compile(r"^/@([A-Za-z0-9_-]+)")


@dataclass(frozen=True)
class PublicationTarget:
    """Normalized publication archive target or direct single-post target."""

    domain: str
    post_slug: str | None = None
    raw_input: str = ""

    @property
    def base_url(self) -> str:
        return f"https://{self.domain}"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# SSRF guard & stdlib urllib JSON fetcher
# ---------------------------------------------------------------------------


def _is_disallowed_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True if the resolved IP is loopback, private, link-local, or non-global."""
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        if _is_disallowed_ip(ip_obj.ipv4_mapped):
            return True

    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_reserved
        or ip_obj.is_multicast
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    )


def validate_public_url(
    raw: Any,
    resolver: Callable[..., list[Any]] = socket.getaddrinfo,
) -> tuple[str, str]:
    """Validate and normalize a public HTTP(S) URL or domain against SSRF.

    Returns `(normalized_url, clean_hostname)`.
    Rejects:
      - Non-http/https schemes, credentials, explicit non-default ports
      - Raw IPv4/IPv6 literals (including IPv4-mapped IPv6)
      - Local/internal hostnames (`localhost`, `.local`, `.internal`, `.home.arpa`, `.arpa`)
      - Any DNS A/AAAA result resolving to loopback, private, link-local,
        reserved, multicast, unspecified, or non-global IPs
    """
    if not isinstance(raw, str):
        raise ValueError("`url` must be a non-empty string.")
    text = raw.strip()
    if not text or len(text) > 2048:
        raise ValueError("`url` must be between 1 and 2048 characters.")
    if any(ch in text for ch in ("\r", "\n", "\t", "\x00", " ")):
        raise ValueError("`url` must not contain whitespace or control characters.")

    if "://" in text:
        parsed = urlparse(text)
        scheme = (parsed.scheme or "").lower()
        if scheme not in {"http", "https"}:
            raise ValueError(f"Unsupported URL scheme {scheme!r}; only http and https are allowed.")
        if parsed.username or parsed.password:
            raise ValueError("URLs with embedded credentials are not allowed.")
        if parsed.port not in (None, 80, 443):
            raise ValueError("URLs with non-standard ports are not allowed.")
        if (scheme == "https" and parsed.port == 80) or (scheme == "http" and parsed.port == 443):
            raise ValueError("Explicit mismatched port is not allowed.")
        host = (parsed.hostname or "").strip().lower()
        path = parsed.path or ""
        query = f"?{parsed.query}" if parsed.query else ""
    else:
        if any(ch in text for ch in ("@", ":", "\\", ";", "`", "$", "|", "&")):
            raise ValueError("Invalid characters in domain or URL.")
        scheme = "https"
        if "/" in text:
            host_part, rest = text.split("/", 1)
            host = host_part.strip().lower()
            if "?" in rest:
                p_part, q_part = rest.split("?", 1)
                path = f"/{p_part}"
                query = f"?{q_part}" if q_part else ""
            else:
                path = f"/{rest}"
                query = ""
        elif "?" in text:
            host_part, q_part = text.split("?", 1)
            host = host_part.strip().lower()
            path = ""
            query = f"?{q_part}" if q_part else ""
        else:
            host = text.lower()
            path = ""
            query = ""

    if host.endswith("."):
        host = host[:-1]

    if not host or len(host) > 253:
        raise ValueError(f"Invalid hostname: {raw!r}")

    if (
        host == "localhost"
        or host.endswith(".localhost")
        or host.endswith(".local")
        or host.endswith(".internal")
        or host.endswith(".home.arpa")
        or host.endswith(".arpa")
    ):
        raise ValueError("Local or internal hostnames are not allowed.")

    if IP_LITERAL_RE.match(host):
        raise ValueError("Raw IP literals are not allowed; provide a public domain name.")
    try:
        ipaddress.ip_address(host.strip("[]"))
        raise ValueError("Raw IP literals are not allowed; provide a public domain name.")
    except ValueError as exc:
        if "Raw IP literals" in str(exc):
            raise

    if not HOST_CHARSET_RE.match(host) or not HOSTNAME_RE.match(host):
        raise ValueError(f"Invalid public hostname: {raw!r}")

    port_num = 443 if scheme == "https" else 80
    try:
        infos = resolver(host, port_num, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"DNS resolution failed for {host}: {exc}") from exc

    if not infos:
        raise ValueError(f"No DNS records found for {host}.")

    for info in infos:
        ip_str = str(info[4][0]).split("%", 1)[0]
        ip_obj = ipaddress.ip_address(ip_str)
        if _is_disallowed_ip(ip_obj):
            raise ValueError(f"Resolved IP {ip_str} for {host} is not permitted (SSRF guard).")

    normalized_url = f"{scheme}://{host}{path}{query}"
    return normalized_url, host


def _is_blocked_host(host: str) -> bool:
    if not host or host in {"localhost", "localhost.localdomain"}:
        return True
    if host.endswith((".local", ".internal", ".localhost", ".arpa")):
        return True
    try:
        ipaddress.ip_address(host.strip("[]"))
        return True
    except ValueError:
        pass
    labels = host.split(".")
    if len(labels) < 2:
        return True
    return not all(HOST_LABEL_RE.match(lbl) for lbl in labels)


def parse_publication_target(raw: str) -> PublicationTarget | None:
    """Normalize a Substack handle, subdomain, custom domain, or full URL."""
    text = (raw or "").strip()
    if not text or any(ch in text for ch in ("\r", "\n", "\t", "\x00", " ")):
        return None

    # Handle bare "@handle"
    if text.startswith("@"):
        handle = text[1:].strip().lower().split("/")[0]
        if HANDLE_RE.match(handle):
            return PublicationTarget(domain=f"{handle}.substack.com", post_slug=None, raw_input=raw)
        return None

    # Handle bare subdomain without dots, scheme, port, or path (e.g. "garymarcus")
    if "://" not in text and "." not in text and "/" not in text and ":" not in text:
        sub = text.lower()
        if sub in {"localhost", "internal", "local"}:
            return None
        if HANDLE_RE.match(sub):
            return PublicationTarget(domain=f"{sub}.substack.com", post_slug=None, raw_input=raw)
        return None

    candidate = text if "://" in text else f"https://{text}"
    parsed = urlparse(candidate)
    if parsed.scheme not in {"http", "https"}:
        return None
    if parsed.username or parsed.password:
        return None
    if parsed.port not in (None, 80, 443):
        return None

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    path = parsed.path or ""

    # Handle https://substack.com/@handle -> handle.substack.com
    if host in {"substack.com", "www.substack.com"}:
        match_at = AT_PATH_RE.match(path)
        if match_at:
            handle = match_at.group(1).lower()
            if HANDLE_RE.match(handle):
                return PublicationTarget(domain=f"{handle}.substack.com", post_slug=None, raw_input=raw)
        return None

    if _is_blocked_host(host):
        return None

    # Detect direct post URLs like https://newsletter.pragmaticengineer.com/p/some-slug
    slug: str | None = None
    match_post = POST_PATH_RE.match(path)
    if match_post:
        slug = match_post.group(1).strip("/")

    return PublicationTarget(domain=host, post_slug=slug, raw_input=raw)


def urllib_get_json(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    resolver: Callable[..., list[Any]] = socket.getaddrinfo,
    timeout_s: float = 12.0,
    retries: int = 2,
    user_agent: str = USER_AGENT,
) -> Any:
    """Fetch JSON from Substack using stdlib urllib with SSRF validation & transparent UA.

    Uses `urllib.request` with `R7Lab-Substack-Radar/1.0.0 (+https://r7ai.xyz/substack)`
    (avoiding headless browsers and HTTP/2 client fingerprints that trigger Cloudflare 403).
    """
    full_url = f"{url}?{urlencode(params)}" if params else url
    normalized_url, _ = validate_public_url(full_url, resolver)

    class _SsrfSafeRedirectHandler(urllib.request.HTTPRedirectHandler):
        def redirect_request(
            self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str
        ) -> Any:
            safe_next, _ = validate_public_url(newurl, resolver)
            return super().redirect_request(req, fp, code, msg, headers, safe_next)

    opener = urllib.request.build_opener(_SsrfSafeRedirectHandler())
    req_headers = {
        "User-Agent": user_agent,
        "Accept": "application/json",
    }

    last_exc: Exception | None = None
    max_attempts = max(1, int(retries))
    for attempt in range(max_attempts):
        req = urllib.request.Request(normalized_url, headers=req_headers, method="GET")
        try:
            with opener.open(req, timeout=timeout_s) as resp:
                raw = resp.read()
                return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code in {429, 500, 502, 503, 504} and attempt < max_attempts - 1:
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                try:
                    wait_s = min(float(retry_after), 4.0) if retry_after else 0.4 * (attempt + 1)
                except ValueError:
                    wait_s = 0.4 * (attempt + 1)
                time.sleep(wait_s)
                continue
            snippet = ""
            try:
                snippet = exc.read(200).decode("utf-8", errors="replace").replace("\n", " ")
            except Exception:  # noqa: BLE001
                pass
            raise RuntimeError(f"Substack HTTP {exc.code} for {normalized_url}: {snippet}") from exc
        except ValueError as exc:
            # Propagate SSRF redirect validation failures directly
            if isinstance(exc, json.JSONDecodeError):
                last_exc = exc
                if attempt < max_attempts - 1:
                    time.sleep(0.4)
                    continue
                raise RuntimeError(f"Substack invalid JSON for {normalized_url}: {exc}") from exc
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_exc = exc
            if attempt < max_attempts - 1:
                time.sleep(0.4)
                continue
            raise RuntimeError(f"Substack request failed for {normalized_url}: {exc}") from exc
    raise RuntimeError(f"Substack request failed for {normalized_url}: {last_exc}")


# ---------------------------------------------------------------------------
# Pure-stdlib HTML -> Markdown & plain text converter
# ---------------------------------------------------------------------------


@dataclass
class _HtmlNode:
    tag: str  # "#root", "#text", or lowercase HTML tag name
    attrs: dict[str, str] = field(default_factory=dict)
    text: str = ""
    children: list[_HtmlNode] = field(default_factory=list)


class _DomBuilder(HTMLParser):
    """Lightweight stdlib HTMLParser DOM builder for Substack article HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _HtmlNode(tag="#root")
        self._stack: list[_HtmlNode] = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        node = _HtmlNode(tag=t, attrs=attr_map)
        self._stack[-1].children.append(node)
        if t not in VOID_HTML_TAGS:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        node = _HtmlNode(tag=t, attrs=attr_map)
        self._stack[-1].children.append(node)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in VOID_HTML_TAGS:
            return
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx].tag == t:
                del self._stack[idx:]
                return

    def handle_data(self, data: str) -> None:
        if data:
            self._stack[-1].children.append(_HtmlNode(tag="#text", text=data))


def _clean_whitespace(text: str) -> str:
    text = text.replace("\u00a0", " ").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _is_noise_node(node: _HtmlNode) -> bool:
    if node.tag == "#text":
        return False
    if node.tag in NOISE_TAGS:
        return True
    class_str = node.attrs.get("class", "").lower()
    if class_str and any(frag in class_str for frag in NOISE_CLASS_FRAGMENTS):
        return True
    data_component = node.attrs.get("data-component-name", "").lower()
    if data_component and any(w in data_component for w in ("subscribe", "paywall", "button", "share")):
        return True
    return False


def _node_text(node: _HtmlNode) -> str:
    if node.tag == "#text":
        return node.text
    if _is_noise_node(node):
        return ""
    if node.tag == "br":
        return "\n"
    return "".join(_node_text(c) for c in node.children)


def _find_first(node: _HtmlNode, tag: str) -> _HtmlNode | None:
    for child in node.children:
        if _is_noise_node(child):
            continue
        if child.tag == tag:
            return child
        found = _find_first(child, tag)
        if found is not None:
            return found
    return None


def _find_all(node: _HtmlNode, tags: set[str], *, recursive: bool = True) -> list[_HtmlNode]:
    out: list[_HtmlNode] = []
    for child in node.children:
        if _is_noise_node(child):
            continue
        if child.tag in tags:
            out.append(child)
        if recursive:
            out.extend(_find_all(child, tags, recursive=True))
    return out


def _render_inline(node: _HtmlNode) -> str:
    if node.tag == "#text":
        text = node.text.replace("\u00a0", " ")
        return re.sub(r"\s+", " ", text)
    if _is_noise_node(node):
        return ""

    name = node.tag
    if name == "br":
        return "\n"
    if name == "img":
        src = node.attrs.get("src", "").strip()
        if not src or src.startswith("data:"):
            return ""
        alt = node.attrs.get("alt", "").strip().replace("]", "")
        return f"![{alt}]({src})"

    inner = "".join(_render_inline(child) for child in node.children)
    if name in {"strong", "b"}:
        trimmed = inner.strip()
        return f"**{trimmed}**" if trimmed else ""
    if name in {"em", "i"}:
        trimmed = inner.strip()
        return f"*{trimmed}*" if trimmed else ""
    if name == "code":
        code_text = _node_text(node).strip()
        return f"`{code_text}`" if code_text else ""
    if name == "a":
        href = node.attrs.get("href", "").strip()
        label = inner.strip()
        if not label:
            return ""
        if href and href.startswith(("http://", "https://", "mailto:")) and label != href:
            return f"[{label}]({href})"
        return label
    return inner


def _render_list(list_node: _HtmlNode, ordered: bool, indent: int = 0) -> str:
    lines: list[str] = []
    prefix_space = "  " * indent
    idx = 1
    for child in list_node.children:
        if child.tag != "li" or _is_noise_node(child):
            continue
        item_parts: list[str] = []
        nested_blocks: list[str] = []
        for sub in child.children:
            if sub.tag in {"ul", "ol"} and not _is_noise_node(sub):
                nested_blocks.append(_render_list(sub, ordered=(sub.tag == "ol"), indent=indent + 1))
            else:
                item_parts.append(_render_inline(sub))
        line_text = re.sub(r"[ \t]+", " ", "".join(item_parts)).strip()
        if line_text:
            marker = f"{idx}." if ordered else "-"
            lines.append(f"{prefix_space}{marker} {line_text}")
            idx += 1
        for nested in nested_blocks:
            if nested:
                lines.append(nested)
    return "\n".join(lines)


def _render_table(table_node: _HtmlNode) -> str:
    rows: list[list[str]] = []
    for tr in _find_all(table_node, {"tr"}, recursive=True):
        cells = [
            re.sub(r"\s+", " ", _render_inline(cell)).strip().replace("|", "\\|")
            for cell in tr.children
            if cell.tag in {"th", "td"} and not _is_noise_node(cell)
        ]
        if any(cells):
            rows.append(cells)
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    norm = [r + [""] * (width - len(r)) for r in rows]
    header = "| " + " | ".join(norm[0]) + " |"
    sep = "| " + " | ".join("---" for _ in range(width)) + " |"
    body = ["| " + " | ".join(r) + " |" for r in norm[1:]]
    return "\n".join([header, sep, *body])


def _render_block(node: _HtmlNode) -> str:
    if node.tag == "#text":
        return node.text.replace("\u00a0", " ").strip()
    if _is_noise_node(node):
        return ""

    name = node.tag
    if name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        level = int(name[1])
        heading = re.sub(r"\s+", " ", _render_inline(node)).strip()
        return f"{'#' * level} {heading}" if heading else ""
    if name == "p":
        return re.sub(r"[ \t]+", " ", _render_inline(node)).strip()
    if name == "hr":
        return "---"
    if name == "pre":
        code_el = _find_first(node, "code")
        raw_code = (_node_text(code_el) if code_el is not None else _node_text(node)).strip("\n")
        return f"```\n{raw_code}\n```" if raw_code.strip() else ""
    if name == "blockquote":
        inner_blocks = [b for b in (_render_block(c) for c in node.children) if b]
        if not inner_blocks:
            return ""
        joined = "\n\n".join(inner_blocks)
        return "\n".join(f"> {ln}" if ln else ">" for ln in joined.splitlines())
    if name == "ul":
        return _render_list(node, ordered=False)
    if name == "ol":
        return _render_list(node, ordered=True)
    if name == "table":
        return _render_table(node)
    if name == "figure":
        parts: list[str] = []
        img = _find_first(node, "img")
        if img is not None:
            img_md = _render_inline(img)
            if img_md:
                parts.append(img_md)
        cap = _find_first(node, "figcaption")
        if cap is not None:
            cap_text = re.sub(r"\s+", " ", _render_inline(cap)).strip()
            if cap_text:
                parts.append(f"*{cap_text}*")
        return "\n".join(parts)
    if name == "img":
        return _render_inline(node)

    # Generic container (div, section, article, #root, etc.)
    child_blocks: list[str] = []
    inline_buf: list[str] = []

    def flush_inline() -> None:
        if inline_buf:
            merged = re.sub(r"[ \t]+", " ", "".join(inline_buf)).strip()
            if merged:
                child_blocks.append(merged)
            inline_buf.clear()

    for child in node.children:
        if child.tag in BLOCK_HTML_TAGS:
            flush_inline()
            rendered = _render_block(child)
            if rendered:
                child_blocks.append(rendered)
        else:
            inline_buf.append(_render_inline(child))
    flush_inline()
    return "\n\n".join(child_blocks)


def _extract_plain_text(node: _HtmlNode) -> str:
    if node.tag == "#text":
        return node.text
    if _is_noise_node(node):
        return ""
    if node.tag == "br":
        return "\n"
    inner = "".join(_extract_plain_text(c) for c in node.children)
    if node.tag in BLOCK_HTML_TAGS or node.tag in {"li", "tr", "figcaption"}:
        return f"\n{inner}\n"
    if node.tag in {"td", "th"}:
        return f"{inner} "
    return inner


def html_to_markdown_and_text(html: str | None) -> tuple[str | None, str | None, int]:
    """Convert Substack body_html into clean Markdown, plain text, and extracted word count."""
    if not html or not html.strip():
        return None, None, 0

    parser = _DomBuilder()
    parser.feed(html)
    parser.close()

    blocks = [b for b in (_render_block(child) for child in parser.root.children) if b]
    markdown = _clean_whitespace("\n\n".join(blocks))

    raw_plain = _extract_plain_text(parser.root)
    plain_lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw_plain.splitlines()]
    plain_text = _clean_whitespace("\n".join(ln for ln in plain_lines if ln))

    if not markdown and not plain_text:
        return None, None, 0

    word_count = len(plain_text.split()) if plain_text else 0
    return markdown or None, plain_text or None, word_count


# ---------------------------------------------------------------------------
# Record normalization & category resolution
# ---------------------------------------------------------------------------


def _safe_int(value: Any, default: int | None = None) -> int | None:
    if value is None or isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _extract_publication_domain(
    pub: dict[str, Any] | None, fallback_domain: str | None = None
) -> str | None:
    if isinstance(pub, dict):
        custom = (pub.get("custom_domain") or "").strip().lower()
        custom_opt = bool(pub.get("custom_domain_optional", False))
        subdomain = (pub.get("subdomain") or "").strip().lower()
        if custom and not custom_opt:
            return custom.removeprefix("https://").removeprefix("http://").strip("/")
        if subdomain:
            return f"{subdomain}.substack.com"
        if custom:
            return custom.removeprefix("https://").removeprefix("http://").strip("/")
        base_url = (pub.get("base_url") or "").strip()
        if base_url:
            host = (urlparse(base_url).hostname or "").lower()
            if host:
                return host
    return fallback_domain


def _extract_publication_from_post(
    post: dict[str, Any], fallback_domain: str | None = None
) -> dict[str, Any]:
    pub = post.get("publication")
    if isinstance(pub, dict) and (pub.get("name") or pub.get("subdomain") or pub.get("custom_domain")):
        return pub
    pub_id = post.get("publication_id")
    for byline in post.get("publishedBylines") or []:
        if not isinstance(byline, dict):
            continue
        for pu in byline.get("publicationUsers") or []:
            if not isinstance(pu, dict):
                continue
            cand = pu.get("publication")
            if isinstance(cand, dict):
                if pub_id is None or cand.get("id") == pub_id:
                    return cand
    for byline in post.get("publishedBylines") or []:
        if not isinstance(byline, dict):
            continue
        for pu in byline.get("publicationUsers") or []:
            if isinstance(pu, dict) and isinstance(pu.get("publication"), dict):
                return pu["publication"]
    return {"subdomain": None, "custom_domain": fallback_domain}


def _extract_authors(
    post: dict[str, Any], pub: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    authors: list[dict[str, Any]] = []
    seen: set[str] = set()
    for b in post.get("publishedBylines") or []:
        if not isinstance(b, dict):
            continue
        name = (b.get("name") or "").strip()
        handle = (b.get("handle") or "").strip() or None
        key = handle or name
        if not key or key in seen:
            continue
        seen.add(key)
        authors.append(
            {
                "name": name or handle,
                "handle": handle,
                "bio": (b.get("bio") or "").strip() or None,
                "photoUrl": b.get("photo_url") or None,
                "url": f"https://substack.com/@{handle}" if handle else None,
            }
        )
    if not authors and isinstance(pub, dict):
        name = (pub.get("author_name") or "").strip()
        handle = (pub.get("author_handle") or "").strip() or None
        if name or handle:
            authors.append(
                {
                    "name": name or handle,
                    "handle": handle,
                    "bio": (pub.get("author_bio") or "").strip() or None,
                    "photoUrl": pub.get("author_photo_url") or None,
                    "url": f"https://substack.com/@{handle}" if handle else None,
                }
            )
    return authors


def normalize_post_record(
    post: dict[str, Any],
    *,
    mode: str,
    fallback_domain: str | None = None,
    publication: dict[str, Any] | None = None,
    include_full_body: bool = True,
    scraped_at: str | None = None,
) -> dict[str, Any]:
    """Normalize a Substack archive, detail, or search post object into a unified record."""
    pub = (
        publication
        if isinstance(publication, dict)
        else _extract_publication_from_post(post, fallback_domain)
    )
    canonical_url = (post.get("canonical_url") or "").strip() or None
    canonical_host = (urlparse(canonical_url).hostname or "").lower() if canonical_url else None
    pub_domain = _extract_publication_domain(pub, fallback_domain=canonical_host or fallback_domain)
    slug = (post.get("slug") or "").strip() or None
    if not canonical_url and pub_domain and slug:
        canonical_url = f"https://{pub_domain}/p/{slug}"

    pub_url = f"https://{pub_domain}" if pub_domain else None
    pub_name = (pub.get("name") or "").strip() or pub_domain

    authors = _extract_authors(post, pub)
    primary_author = authors[0] if authors else {}

    audience = (post.get("audience") or "everyone").strip()
    is_paywalled = audience != "everyone"

    tags: list[str] = []
    for t in post.get("postTags") or []:
        if isinstance(t, dict) and t.get("name") and not t.get("hidden"):
            tags.append(str(t["name"]).strip())

    body_html = post.get("body_html") if include_full_body else None
    body_markdown: str | None = None
    body_text: str | None = None
    body_word_count = 0

    if include_full_body and body_html:
        body_markdown, body_text, body_word_count = html_to_markdown_and_text(body_html)

    truncated = (post.get("truncated_body_text") or "").strip() or None
    if not body_text and truncated:
        body_text = truncated
        body_word_count = len(truncated.split())

    description = (
        (post.get("description") or post.get("subtitle") or truncated or "").strip() or None
    )

    return {
        "recordType": "post",
        "mode": mode,
        "id": post.get("id"),
        "slug": slug,
        "title": (post.get("title") or "").strip() or None,
        "subtitle": (post.get("subtitle") or "").strip() or None,
        "description": description,
        "publicationId": post.get("publication_id") or pub.get("id"),
        "publicationName": pub_name,
        "publicationDomain": pub_domain,
        "publicationUrl": pub_url,
        "canonicalUrl": canonical_url,
        "author": primary_author.get("name"),
        "authorName": primary_author.get("name"),
        "authorHandle": primary_author.get("handle"),
        "authorUrl": primary_author.get("url"),
        "authorBio": primary_author.get("bio"),
        "authors": authors,
        "publishedAt": post.get("post_date"),
        "updatedAt": post.get("updated_at"),
        "postType": post.get("type") or "newsletter",
        "audience": audience,
        "isPaywalled": is_paywalled,
        "language": post.get("language") or pub.get("language"),
        "wordCount": _safe_int(post.get("wordcount")),
        "bodyWordCount": body_word_count,
        "reactions": _safe_int(post.get("reaction_count"), 0),
        "comments": _safe_int(post.get("comment_count"), 0),
        "restacks": _safe_int(post.get("restacks"), 0),
        "tags": tags,
        "coverImage": post.get("cover_image") or None,
        "podcastUrl": post.get("podcast_url") or None,
        "podcastDuration": _safe_int(post.get("podcast_duration")),
        "bodyMarkdown": body_markdown,
        "bodyText": body_text,
        "scrapedAt": scraped_at or utc_now_iso(),
    }


def normalize_note_record(
    item: dict[str, Any],
    *,
    scraped_at: str | None = None,
) -> dict[str, Any]:
    """Normalize a Substack Note ('comment') item from global search."""
    comment = item.get("comment") if isinstance(item.get("comment"), dict) else {}
    context = item.get("context") if isinstance(item.get("context"), dict) else {}
    pub = item.get("publication") if isinstance(item.get("publication"), dict) else {}
    attached_post = item.get("post") if isinstance(item.get("post"), dict) else {}

    users = context.get("users") if isinstance(context.get("users"), list) else []
    user0 = users[0] if users and isinstance(users[0], dict) else {}

    note_id = comment.get("id")
    author_name = (comment.get("name") or user0.get("name") or "").strip() or None
    author_handle = (comment.get("handle") or user0.get("handle") or "").strip() or None
    author_bio = (user0.get("bio") or "").strip() or None
    author_url = f"https://substack.com/@{author_handle}" if author_handle else None

    body_text = _clean_whitespace(str(comment.get("body") or "")) or None
    first_line = (body_text.splitlines()[0] if body_text else "").strip()
    title = (first_line[:137] + "...") if len(first_line) > 140 else (first_line or None)

    canonical_url = (
        f"https://substack.com/@{author_handle}/note/c-{note_id}"
        if author_handle and note_id
        else (f"https://substack.com/notes/post/c-{note_id}" if note_id else None)
    )
    pub_domain = _extract_publication_domain(pub)
    pub_url = f"https://{pub_domain}" if pub_domain else None

    return {
        "recordType": "note",
        "mode": "search",
        "id": note_id,
        "slug": None,
        "title": title,
        "subtitle": None,
        "description": body_text[:280] if body_text else None,
        "publicationId": pub.get("id"),
        "publicationName": (pub.get("name") or "").strip() or None,
        "publicationDomain": pub_domain,
        "publicationUrl": pub_url,
        "canonicalUrl": canonical_url,
        "quotedPostUrl": attached_post.get("canonical_url") or None,
        "author": author_name,
        "authorName": author_name,
        "authorHandle": author_handle,
        "authorUrl": author_url,
        "authorBio": author_bio,
        "authors": [
            {
                "name": author_name,
                "handle": author_handle,
                "bio": author_bio,
                "photoUrl": comment.get("photo_url") or user0.get("photo_url"),
                "url": author_url,
            }
        ]
        if (author_name or author_handle)
        else [],
        "publishedAt": comment.get("date") or context.get("timestamp"),
        "updatedAt": None,
        "postType": "note",
        "audience": "everyone",
        "isPaywalled": False,
        "language": pub.get("language"),
        "wordCount": len(body_text.split()) if body_text else 0,
        "bodyWordCount": len(body_text.split()) if body_text else 0,
        "reactions": _safe_int(comment.get("reaction_count"), 0),
        "comments": _safe_int(comment.get("children_count"), 0),
        "restacks": _safe_int(comment.get("restacks"), 0),
        "tags": [],
        "coverImage": None,
        "podcastUrl": None,
        "podcastDuration": None,
        "bodyMarkdown": body_text,
        "bodyText": body_text,
        "scrapedAt": scraped_at or utc_now_iso(),
    }


def normalize_leaderboard_record(
    item: dict[str, Any],
    *,
    rank: int,
    leaderboard_type: str,
    leaderboard_title: str | None,
    category: dict[str, Any],
    scraped_at: str | None = None,
) -> dict[str, Any]:
    """Normalize a Substack category leaderboard item into a clean record."""
    pub = item.get("publication") if isinstance(item.get("publication"), dict) else {}
    user = item.get("user") if isinstance(item.get("user"), dict) else {}

    subdomain = (pub.get("subdomain") or "").strip().lower() or None
    custom_domain = (pub.get("custom_domain") or "").strip().lower() or None
    effective_domain = _extract_publication_domain(pub)
    pub_url = f"https://{effective_domain}" if effective_domain else None

    author_name = (pub.get("author_name") or user.get("name") or "").strip() or None
    author_handle = (pub.get("author_handle") or user.get("handle") or "").strip() or None
    author_bio = (pub.get("author_bio") or user.get("bio") or "").strip() or None
    author_url = f"https://substack.com/@{author_handle}" if author_handle else None

    subscriber_tier = (
        pub.get("freeSubscriberCountOrderOfMagnitude")
        or pub.get("rankingDetailFreeIncluded")
        or None
    )
    paid_tier = pub.get("rankingDetail") or None

    return {
        "recordType": "leaderboard_publication",
        "mode": "leaderboard",
        "rank": rank,
        "leaderboardType": leaderboard_type,
        "leaderboardTitle": leaderboard_title,
        "categoryId": str(category.get("id")),
        "categorySlug": category.get("slug"),
        "categoryName": category.get("name"),
        "id": pub.get("id"),
        "publicationId": pub.get("id"),
        "publicationName": (pub.get("name") or "").strip() or effective_domain,
        "title": (pub.get("name") or "").strip() or effective_domain,
        "subdomain": subdomain,
        "customDomain": custom_domain,
        "publicationDomain": effective_domain,
        "publicationUrl": pub_url,
        "canonicalUrl": pub_url,
        "description": (pub.get("hero_text") or "").strip() or None,
        "author": author_name,
        "authorName": author_name,
        "authorHandle": author_handle,
        "authorUrl": author_url,
        "authorBio": author_bio,
        "bestsellerTier": _safe_int(
            pub.get("author_bestseller_tier") or user.get("bestseller_tier")
        ),
        "paidTier": paid_tier,
        "paidOrderOfMagnitude": _safe_int(pub.get("rankingDetailOrderOfMagnitude")),
        "subscriberTier": subscriber_tier,
        "totalSubscribersOrderOfMagnitude": _safe_int(
            pub.get("rankingDetailFreeIncludedOrderOfMagnitude")
        ),
        "paymentsEnabled": pub.get("payments_state") == "enabled",
        "podcastEnabled": bool(pub.get("podcast_enabled") or pub.get("has_podcast")),
        "language": pub.get("language"),
        "logoUrl": pub.get("logo_url") or None,
        "firstPostDate": pub.get("first_post_date"),
        "createdAt": pub.get("created_at"),
        "scrapedAt": scraped_at or utc_now_iso(),
    }


def resolve_category(query: str, categories: list[dict[str, Any]]) -> dict[str, Any]:
    """Resolve a user-supplied category slug, name, alias, or numeric ID."""
    raw = (query or "technology").strip()
    if not raw:
        raw = "technology"
    low = raw.lower()
    mapped = CATEGORY_ALIASES.get(low, low)

    for cat in categories:
        if str(cat.get("id", "")).strip().lower() == mapped:
            return cat
    for cat in categories:
        slug = str(cat.get("slug") or "").strip().lower()
        canonical = str(cat.get("canonical_name") or "").strip().lower()
        name = str(cat.get("name") or "").strip().lower()
        if mapped in {slug, canonical, name}:
            return cat

    for cat in categories:
        haystack = " ".join(
            str(cat.get(k) or "").strip().lower() for k in ("slug", "canonical_name", "name")
        )
        if mapped in haystack:
            return cat

    valid_slugs = ", ".join(str(c.get("slug")) for c in categories[:12])
    raise ValueError(
        f"Unknown Substack category {query!r}. Examples of valid categories: {valid_slugs}..."
    )


# ---------------------------------------------------------------------------
# Async high-level operations (backed by stdlib urllib in worker threads)
# ---------------------------------------------------------------------------

JsonFetcher = Callable[[str, dict[str, Any] | None, float], Any]


def _make_default_fetcher(
    resolver: Callable[..., list[Any]] = socket.getaddrinfo,
) -> JsonFetcher:
    def _fetch(url: str, params: dict[str, Any] | None, timeout_s: float) -> Any:
        return urllib_get_json(url, params=params, resolver=resolver, timeout_s=timeout_s)

    return _fetch


async def fetch_substack_archive_async(
    *,
    publication: str,
    sort: str = "new",
    limit: int = 10,
    include_body: bool = False,
    fetcher: JsonFetcher | None = None,
    resolver: Callable[..., list[Any]] = socket.getaddrinfo,
    timeout_s: float = 25.0,
) -> dict[str, Any]:
    """Fetch archive posts or a single /p/<slug> post from a Substack publication."""
    raw_pub = (publication or "").strip()
    if len(raw_pub) < 2 or len(raw_pub) > 200:
        raise ValueError(
            "`publication` must be 2-200 characters "
            "(e.g. 'garymarcus.substack.com' or 'newsletter.pragmaticengineer.com')."
        )
    target = parse_publication_target(raw_pub)
    if target is None:
        raise ValueError(
            f"Invalid Substack publication or post URL: {raw_pub!r}. "
            "Provide a subdomain, custom domain, @handle, or /p/<slug> URL."
        )
    await asyncio.to_thread(validate_public_url, f"https://{target.domain}", resolver)

    sort_clean = (sort or "new").strip().lower()
    if sort_clean not in VALID_SORTS:
        raise ValueError("`sort` must be 'new' or 'top'.")

    get_json_sync = fetcher or _make_default_fetcher(resolver)
    per_req_timeout = max(5.0, min(timeout_s - 3.0, 12.0))
    scraped_at = utc_now_iso()

    async def _get_json(url: str, params: dict[str, Any] | None = None) -> Any:
        return await asyncio.to_thread(get_json_sync, url, params, per_req_timeout)

    sem = asyncio.Semaphore(4)

    async def _fetch_post_detail(domain: str, slug: str) -> dict[str, Any] | None:
        detail_url = f"https://{domain}/api/v1/posts/{quote(slug, safe='')}"
        async with sem:
            try:
                data = await _get_json(detail_url)
                return data if isinstance(data, dict) else None
            except Exception:  # noqa: BLE001
                return None

    records: list[dict[str, Any]] = []
    effective_include_body = bool(include_body)
    if target.post_slug:
        effective_include_body = True
        detail = await _fetch_post_detail(target.domain, target.post_slug)
        if detail:
            records.append(
                normalize_post_record(
                    detail,
                    mode="archive",
                    fallback_domain=target.domain,
                    include_full_body=True,
                    scraped_at=scraped_at,
                )
            )
    else:
        collected: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        cursor: str | None = None
        seen_cursors: set[str] = set()
        max_pages = max(4, (limit // ARCHIVE_PAGE_LIMIT) + 3)

        for _ in range(max_pages):
            if len(collected) >= limit:
                break
            batch_sz = min(ARCHIVE_PAGE_LIMIT, limit - len(collected))
            params: dict[str, Any] = {"sort": sort_clean, "limit": batch_sz}
            if cursor:
                params["cursor"] = cursor
            data = await _get_json(f"https://{target.domain}/api/v1/archive", params=params)
            if isinstance(data, dict):
                posts = data.get("posts") or []
                next_cursor = data.get("nextCursor")
            elif isinstance(data, list):
                posts = data
                next_cursor = None
            else:
                break
            if not posts:
                break
            added = 0
            for post in posts:
                if not isinstance(post, dict):
                    continue
                pk = str(post.get("id") or post.get("slug") or "")
                if pk and pk in seen_ids:
                    continue
                if pk:
                    seen_ids.add(pk)
                collected.append(post)
                added += 1
                if len(collected) >= limit:
                    break
            if added == 0 or not next_cursor or str(next_cursor) in seen_cursors:
                break
            seen_cursors.add(str(next_cursor))
            cursor = str(next_cursor)

        if effective_include_body:
            async def _enrich_archive_post(post: dict[str, Any]) -> dict[str, Any]:
                if post.get("body_html"):
                    return normalize_post_record(
                        post,
                        mode="archive",
                        fallback_domain=target.domain,
                        include_full_body=True,
                        scraped_at=scraped_at,
                    )
                slug = str(post.get("slug") or "").strip()
                detail_domain = target.domain
                canonical = str(post.get("canonical_url") or "")
                if canonical:
                    chost = (urlparse(canonical).hostname or "").strip().lower()
                    if chost and chost != target.domain:
                        try:
                            await asyncio.to_thread(
                                validate_public_url, f"https://{chost}", resolver
                            )
                            detail_domain = chost
                        except ValueError:
                            detail_domain = target.domain
                detail = await _fetch_post_detail(detail_domain, slug) if slug else None
                merged = {**post, **detail} if detail else post
                return normalize_post_record(
                    merged,
                    mode="archive",
                    fallback_domain=detail_domain,
                    include_full_body=True,
                    scraped_at=scraped_at,
                )

            records = list(await asyncio.gather(*(_enrich_archive_post(p) for p in collected)))
        else:
            records = [
                normalize_post_record(
                    post,
                    mode="archive",
                    fallback_domain=target.domain,
                    include_full_body=False,
                    scraped_at=scraped_at,
                )
                for post in collected
            ]

    return {
        "mode": "archive",
        "publication": target.domain,
        "sort": sort_clean,
        "include_body": effective_include_body,
        "count": len(records),
        "records": records,
        "bulk_actor_url": APIFY_ACTOR_URL,
    }


async def fetch_substack_leaderboard_async(
    *,
    category: str = "technology",
    ranking: str = "paid",
    limit: int = 10,
    fetcher: JsonFetcher | None = None,
    resolver: Callable[..., list[Any]] = socket.getaddrinfo,
    timeout_s: float = 25.0,
) -> dict[str, Any]:
    """Fetch official Substack category leaderboards across all 35 categories."""
    cat_clean = (category or "technology").strip()
    if len(cat_clean) > 64:
        raise ValueError("`category` must be at most 64 characters.")
    if not cat_clean:
        cat_clean = "technology"

    rank_clean = (ranking or "paid").strip().lower()
    if rank_clean not in VALID_RANKINGS:
        raise ValueError("`ranking` must be one of: 'paid', 'trending', 'all'.")

    get_json_sync = fetcher or _make_default_fetcher(resolver)
    per_req_timeout = max(5.0, min(timeout_s - 3.0, 12.0))
    scraped_at = utc_now_iso()

    async def _get_json(url: str, params: dict[str, Any] | None = None) -> Any:
        return await asyncio.to_thread(get_json_sync, url, params, per_req_timeout)

    try:
        resolved_cat = resolve_category(cat_clean, FALLBACK_CATEGORIES)
    except ValueError:
        live_cats = await _get_json("https://substack.com/api/v1/categories")
        categories = (
            live_cats if isinstance(live_cats, list) and live_cats else FALLBACK_CATEGORIES
        )
        resolved_cat = resolve_category(cat_clean, categories)

    cat_id = resolved_cat["id"]
    records: list[dict[str, Any]] = []
    seen_pub_ids: set[str] = set()
    leaderboard_title: str | None = None
    max_pages = max(5, (limit // 20) + 3)

    for page in range(max_pages):
        if len(records) >= limit:
            break
        lb_url = f"https://substack.com/api/v1/category/leaderboard/{quote(str(cat_id), safe='')}/{rank_clean}"
        data = await _get_json(lb_url, params={"page": page})
        if not isinstance(data, dict):
            break
        if leaderboard_title is None and data.get("title"):
            leaderboard_title = str(data["title"])
        items = data.get("items") or []
        if not items:
            break
        added = 0
        for item in items:
            if not isinstance(item, dict):
                continue
            pub = item.get("publication") or {}
            pub_key = str(
                pub.get("id") or pub.get("subdomain") or pub.get("custom_domain") or len(records)
            )
            if pub_key in seen_pub_ids:
                continue
            seen_pub_ids.add(pub_key)
            records.append(
                normalize_leaderboard_record(
                    item,
                    rank=len(records) + 1,
                    leaderboard_type=rank_clean,
                    leaderboard_title=leaderboard_title,
                    category=resolved_cat,
                    scraped_at=scraped_at,
                )
            )
            added += 1
            if len(records) >= limit:
                break
        if added == 0 or not data.get("more"):
            break

    return {
        "mode": "leaderboard",
        "category": resolved_cat.get("slug"),
        "category_name": resolved_cat.get("name"),
        "ranking": rank_clean,
        "leaderboard_title": leaderboard_title,
        "count": len(records),
        "records": records,
        "bulk_actor_url": APIFY_ACTOR_URL,
    }


async def search_substack_posts_async(
    *,
    query: str,
    content_type: str = "all",
    limit: int = 10,
    cursor: str = "",
    include_body: bool = False,
    fetcher: JsonFetcher | None = None,
    resolver: Callable[..., list[Any]] = socket.getaddrinfo,
    timeout_s: float = 25.0,
) -> dict[str, Any]:
    """Search Substack globally across newsletter posts and Notes with cursor pagination."""
    query_clean = (query or "").strip()
    if not query_clean or len(query_clean) > 120:
        raise ValueError("`query` is required and must be 1-120 characters.")

    ct_clean = (content_type or "all").strip().lower()
    if ct_clean not in VALID_CONTENT_TYPES:
        raise ValueError("`content_type` must be one of: 'all', 'posts', 'notes'.")

    raw_cursor = (cursor or "").strip()
    if len(raw_cursor) > 512:
        raise ValueError("`cursor` must be at most 512 characters.")

    get_json_sync = fetcher or _make_default_fetcher(resolver)
    per_req_timeout = max(5.0, min(timeout_s - 3.0, 12.0))
    scraped_at = utc_now_iso()

    async def _get_json(url: str, params: dict[str, Any] | None = None) -> Any:
        return await asyncio.to_thread(get_json_sync, url, params, per_req_timeout)

    raw_items: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    cur: str | None = raw_cursor or None
    seen_cursors: set[str] = {cur} if cur else set()
    next_cursor_out: str | None = None
    pages_fetched = 0
    max_pages = max(6, (limit // 10) + 4)

    for _ in range(max_pages):
        if len(raw_items) >= limit:
            break
        params: dict[str, Any] = {"query": query_clean}
        if cur:
            params["cursor"] = cur
        else:
            params["page"] = 0
        data = await _get_json("https://substack.com/api/v1/top/search", params=params)
        pages_fetched += 1
        if not isinstance(data, dict):
            next_cursor_out = None
            break
        items = data.get("items") or []
        if not items:
            next_cursor_out = None
            break
        new_seen = 0
        for item in items:
            if not isinstance(item, dict):
                continue
            ekey = str(item.get("entity_key") or "")
            if ekey and ekey in seen_keys:
                continue
            if ekey:
                seen_keys.add(ekey)
            new_seen += 1
            itype = item.get("type")
            if ct_clean == "posts" and itype != "post":
                continue
            if ct_clean == "notes" and itype != "comment":
                continue
            if itype not in {"post", "comment"}:
                continue
            raw_items.append(item)
            if len(raw_items) >= limit:
                break
        next_cursor = data.get("nextCursor")
        next_cursor_str = str(next_cursor).strip() if next_cursor else None
        if next_cursor_str and next_cursor_str not in seen_cursors:
            next_cursor_out = next_cursor_str
        else:
            next_cursor_out = None
        if len(raw_items) >= limit:
            break
        if new_seen == 0 or not next_cursor_out:
            break
        seen_cursors.add(next_cursor_out)
        cur = next_cursor_out

    sem = asyncio.Semaphore(4)

    async def _fetch_post_detail(domain: str, slug: str) -> dict[str, Any] | None:
        detail_url = f"https://{domain}/api/v1/posts/{quote(slug, safe='')}"
        async with sem:
            try:
                data = await _get_json(detail_url)
                return data if isinstance(data, dict) else None
            except Exception:  # noqa: BLE001
                return None

    async def _build_search_rec(item: dict[str, Any]) -> dict[str, Any]:
        if item.get("type") == "comment":
            return normalize_note_record(item, scraped_at=scraped_at)
        post = item.get("post") if isinstance(item.get("post"), dict) else {}
        pub = item.get("publication") if isinstance(item.get("publication"), dict) else {}
        pub_domain = _extract_publication_domain(pub)
        canonical = str(post.get("canonical_url") or "")
        if not pub_domain and canonical:
            pub_domain = (urlparse(canonical).hostname or "").strip().lower() or None
        if include_body and pub_domain and post.get("slug"):
            try:
                await asyncio.to_thread(validate_public_url, f"https://{pub_domain}", resolver)
                detail = await _fetch_post_detail(pub_domain, str(post["slug"]))
                if detail:
                    post = {**post, **detail}
            except ValueError:
                pass
        return normalize_post_record(
            post,
            mode="search",
            fallback_domain=pub_domain,
            publication=pub if pub else None,
            include_full_body=bool(include_body),
            scraped_at=scraped_at,
        )

    records = list(await asyncio.gather(*(_build_search_rec(it) for it in raw_items)))
    return {
        "mode": "search",
        "query": query_clean,
        "content_type": ct_clean,
        "include_body": bool(include_body),
        "pages_fetched": pages_fetched,
        "next_cursor": next_cursor_out,
        "count": len(records),
        "records": records,
        "bulk_actor_url": APIFY_ACTOR_URL,
    }
