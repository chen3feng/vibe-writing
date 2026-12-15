"""Fetch and parse Google AI Mode shared conversations.

Share URLs look like::

    https://share.google/aimode/<id>

The share link redirects to a Google AI Mode search page that renders the
whole conversation client-side.  Google may serve an anti-bot interstitial
(``google.com/sorry``) to a fresh browser profile, so the fetcher reuses a
persistent browser profile and, if needed, warms it up on ``google.com`` first.

Rendered conversation turns are marked with ``data-scope-id="turn"``.  Each
turn has a user block (``div.ilZyRc``) and an answer block whose Markdown body
lives in ``div.mZJni``.  Code blocks are wrapped in
``div.aiModeUiCodeBlock__Container`` with the language label above the
``<pre>`` and a UI disclaimer and copy button below it; both are stripped.

Library usage::

    from vibe_writing.fetch_google_aimode import fetch_and_parse, parse_google_aimode_html
    turns = fetch_and_parse("https://share.google/aimode/xxx")
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

from vibe_writing._browser import _DEFAULT_USER_AGENT, _scroll_through_page
from vibe_writing._markdown import _RX_WS, _normalize

# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------


def _parse_aimode_url(url: str) -> str | None:
    """Return the share id for a Google AI Mode share URL, or None."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    path = parsed.path

    if host == "share.google" and path.startswith("/aimode/"):
        share_id = path[len("/aimode/") :].strip("/")
        if share_id and "/" not in share_id:
            return share_id

    # The redirected form: google.com/share.google?q=aimode/<id>
    if host == "www.google.com" and path == "/share.google":
        q = (parse_qs(parsed.query).get("q") or [""])[0]
        if q.startswith("aimode/"):
            share_id = q[len("aimode/") :].strip("/")
            if share_id:
                return share_id

    return None


def is_google_aimode_url(url: str) -> bool:
    """Return True if *url* looks like a Google AI Mode share link."""
    return _parse_aimode_url(url) is not None


# ---------------------------------------------------------------------------
# Core functions
# ---------------------------------------------------------------------------


def parse_google_aimode_html(html: str) -> list[dict]:
    """Parse rendered Google AI Mode share page HTML into conversation turns.

    Args:
        html: Fully rendered HTML from a Google AI Mode share page.

    Returns:
        A list of dicts with keys ``role`` (``'user'`` | ``'model'``) and ``text``.
    """
    soup = BeautifulSoup(html, "html.parser")

    turn_nodes = soup.find_all(attrs={"data-scope-id": "turn"})
    turns: list[dict] = []
    for node in turn_nodes:
        question = _extract_question(node)
        answer = _extract_answer(node)
        if question:
            turns.append({"role": "user", "text": question})
        if answer:
            turns.append({"role": "model", "text": answer})

    if turns:
        return turns

    # Fallback: raw body text (e.g. an anti-bot interstitial page)
    for tag in soup(["script", "style", "noscript", "meta", "link"]):
        tag.decompose()
    body_text = soup.get_text(separator="\n", strip=True)
    if body_text:
        return [{"role": "unknown", "text": body_text}]
    return []


def fetch_and_parse(
    url: str,
    *,
    proxy: str | None = None,
    profile_dir: str | None = None,
    **kwargs,
) -> list[dict]:
    """One-step convenience: fetch a Google AI Mode share URL and parse turns.

    Args:
        url: A Google AI Mode share URL.
        proxy: Optional HTTP(S) proxy passed to the browser.
        profile_dir: Directory for the persistent Chrome profile.  Google
            serves fewer interstitials to a profile with cookies; a temporary
            profile is used when omitted.
        **kwargs: Passed to :func:`_fetch_rendered_html_persistent`.

    Returns:
        A list of conversation turn dicts.
    """
    html = _fetch_rendered_html_persistent(
        url, proxy=proxy, profile_dir=profile_dir, **kwargs
    )
    return parse_google_aimode_html(html)


# ---------------------------------------------------------------------------
# Browser fetching
# ---------------------------------------------------------------------------


def _fetch_rendered_html_persistent(
    url: str,
    *,
    wait_seconds: int = 8,
    timeout_ms: int = 60000,
    proxy: str | None = None,
    profile_dir: str | None = None,
    wait_for_selector: str = '[data-scope-id="turn"]',
    **kwargs,
) -> str:
    """Render *url* in a persistent Chrome profile.

    The profile keeps Google cookies between requests.  If the first load lands
    on the anti-bot page, retry after visiting ``https://www.google.com/`` to
    obtain cookies.
    """
    from playwright.sync_api import sync_playwright

    proxy = proxy or os.environ.get("HTTPS_PROXY") or os.environ.get("ALL_PROXY")
    temp_profile = profile_dir is None
    if profile_dir is None:
        profile_dir = tempfile.mkdtemp(prefix="vibe-google-profile-")

    launch_options: dict = {
        "channel": "chrome",
        "headless": False,
        "locale": "zh-CN",
        "viewport": {"width": 1280, "height": 2000},
        "args": ["--disable-blink-features=AutomationControlled"],
        "user_agent": _DEFAULT_USER_AGENT,
    }
    if proxy:
        launch_options["proxy"] = {"server": proxy}

    try:
        with sync_playwright() as p:
            context = p.chromium.launch_persistent_context(
                profile_dir, **launch_options
            )
            try:
                page = context.pages[0] if context.pages else context.new_page()
                html = _load_and_render(
                    page, url, wait_seconds, timeout_ms, wait_for_selector
                )
                if not _has_turns(html):
                    page.goto(
                        "https://www.google.com/",
                        wait_until="domcontentloaded",
                        timeout=timeout_ms,
                    )
                    page.wait_for_timeout(2000)
                    html = _load_and_render(
                        page, url, wait_seconds, timeout_ms, wait_for_selector
                    )
                return html
            finally:
                context.close()
    finally:
        if temp_profile:
            shutil.rmtree(Path(profile_dir), ignore_errors=True)


def _load_and_render(page, url, wait_seconds, timeout_ms, wait_for_selector) -> str:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

    page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
    try:
        page.wait_for_selector(wait_for_selector, timeout=timeout_ms)
    except PlaywrightTimeoutError:
        pass
    page.wait_for_timeout(wait_seconds * 1000)
    _scroll_through_page(page)
    return page.content()


def _has_turns(html: str) -> bool:
    return 'data-scope-id="turn"' in html


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _extract_question(node: Tag) -> str:
    question = node.find("div", class_="ilZyRc")
    if question is None:
        return ""
    body = question.find("div", class_="tbIZh")
    if body is None:
        return ""
    return _normalize(body.get_text(" ", strip=True))


def _extract_answer(node: Tag) -> str:
    body = node.find("div", class_="mZJni")
    if body is None:
        return ""
    converter = _GoogleAIModeConverter()
    markdown = converter.blocks(body)
    return _normalize(markdown)


_UI_MARKERS = (
    "答得好",
    "答得不好",
    "详细信息",
    "此对话的副本",
    "感谢您告诉我们",
    "请谨慎使用此类代码",
    "隐私权政策",
)


def _is_ui_text(text: str) -> bool:
    return any(marker in text for marker in _UI_MARKERS)


class _GoogleAIModeConverter:
    """Convert Google AI Mode answer blocks to GitHub-flavoured Markdown."""

    # -- block-level ------------------------------------------------------

    def blocks(self, node: Tag, depth: int = 0) -> str:
        """Render the block-level children of *node*."""
        parts: list[str] = []
        for child in node.children:
            parts.append(self.block(child, depth))
        return "".join(parts)

    def block(self, child, depth: int = 0) -> str:
        if not isinstance(child, Tag):
            return ""
        name = (child.name or "").lower()
        classes = child.get("class") or []
        text = _normalize(child.get_text(" ", strip=True))

        if name in ("script", "style", "noscript", "svg", "button"):
            return ""
        if child.get("data-crb-el") is not None or child.get("hidden") is not None:
            return ""
        if "aiModeUiCodeBlock__Container" in classes:
            return self._code_block(child)
        if name == "hr":
            return "\n\n---\n\n"
        if child.get("role") == "heading":
            level = int(child.get("aria-level") or 3)
            return f"\n\n{'#' * level} {text}\n\n" if text else ""
        if name in ("ul", "ol"):
            return self._list(child, depth)
        if name == "blockquote":
            inner = self.blocks(child, depth).strip()
            if not inner:
                return ""
            quoted = "\n".join(
                f"> {line}" if line else ">" for line in inner.splitlines()
            )
            return f"\n\n{quoted}\n\n"
        if name == "table":
            return "\n\n" + self._table(child) + "\n\n"
        if name == "pre":
            return self._code_block(child)
        if name == "div" and "n6owBd" in classes:
            if _is_ui_text(text):
                return ""
            inline = self.inline_children(child).strip()
            return f"\n\n{inline}\n\n" if inline else ""
        if name == "div":
            # Wrappers: display:contents containers, nested layout divs,
            # empty spacers, feedback bars and legal footers.  Recurse when
            # the div contains block-level content anywhere below it; skip
            # leaf-level UI/legal text.
            if self._contains_block(child) or not text:
                return self.blocks(child, depth)
            if _is_ui_text(text):
                return ""
            inline = self.inline_children(child).strip()
            return f"\n\n{inline}\n\n" if inline else ""
        if name in ("p", "section", "article"):
            inline = self.inline_children(child).strip()
            return f"\n\n{inline}\n\n" if inline else ""
        # Unknown block-level wrapper: recurse.
        return self.blocks(child, depth)

    def _is_block_tag(self, node: Tag) -> bool:
        name = (node.name or "").lower()
        classes = node.get("class") or []
        if node.get("data-crb-el") is not None or node.get("hidden") is not None:
            return False
        return (
            name in ("ul", "ol", "blockquote", "table", "pre", "hr")
            or "aiModeUiCodeBlock__Container" in classes
            or node.get("role") == "heading"
            or "n6owBd" in classes
        )

    def _contains_block(self, node: Tag) -> bool:
        for descendant in node.find_all(True):
            if (
                descendant.get("data-crb-el") is not None
                or descendant.get("hidden") is not None
            ):
                continue
            if self._is_block_tag(descendant):
                return True
        return False

    # -- inline -----------------------------------------------------------

    def inline_children(self, node: Tag) -> str:
        return "".join(self.inline(child) for child in node.children)

    def inline(self, node) -> str:
        if isinstance(node, Comment):
            return ""
        if isinstance(node, NavigableString):
            text = str(node)
            if _is_template_marker(text):
                return ""
            return _RX_WS.sub(" ", text)
        if not isinstance(node, Tag):
            return ""
        name = (node.name or "").lower()
        classes = node.get("class") or []

        if name in ("script", "style", "noscript", "svg", "button"):
            return ""
        if node.get("data-crb-el") is not None or node.get("hidden") is not None:
            return ""
        if "DHPVt" in classes or "Wg1cdb" in classes:
            # Citation / "related results" chip, not answer content.
            return ""
        if "lrmywc" in classes and node.get("data-skip-highlighting") is not None:
            # Screen-reader highlight markers, not answer content.
            return ""
        if name == "br":
            return "  \n"
        if name == "code":
            return _code_span(node)
        if name == "span" and "pFdXHe" in classes:
            return _link_from_span(node)
        if name == "a":
            return _link_md_google(node)
        if name in ("strong", "b"):
            inner = self.inline_children(node).strip()
            return f"**{inner}**" if inner else ""
        if name in ("em", "i"):
            inner = self.inline_children(node).strip()
            return f"*{inner}*" if inner else ""
        if name in ("del", "s", "strike"):
            inner = self.inline_children(node).strip()
            return f"~~{inner}~~" if inner else ""
        if name == "img":
            src = (node.get("src") or "").strip()
            alt = _normalize(node.get("alt") or "")
            return f"![{alt}]({src})" if src else ""
        return self.inline_children(node)

    # -- lists ------------------------------------------------------------

    def _list(self, node: Tag, depth: int = 0) -> str:
        ordered = (node.name or "").lower() == "ol"
        lines: list[str] = []
        number = 1
        for item in node.find_all("li", recursive=False):
            marker = f"{number}." if ordered else "-"
            number += 1
            inline_parts: list[str] = []
            extra_blocks: list[str] = []
            nested_lists: list[str] = []
            for child in item.children:
                if isinstance(child, Comment):
                    continue
                if isinstance(child, NavigableString):
                    text = str(child)
                    if not _is_template_marker(text):
                        inline_parts.append(_RX_WS.sub(" ", text))
                    continue
                if not isinstance(child, Tag):
                    continue
                classes = child.get("class") or []
                if "aiModeUiCodeBlock__Container" in classes:
                    extra_blocks.append(self._code_block(child).strip())
                elif child.name in ("ul", "ol"):
                    nested_lists.append(self._list(child, depth + 1))
                elif child.name in ("div", "p") and self._is_block_tag(child):
                    extra_blocks.append(self.block(child, depth + 1).strip())
                else:
                    inline_parts.append(self.inline(child))
            content = _RX_WS.sub(" ", "".join(inline_parts)).strip()
            if not content and not extra_blocks and not nested_lists:
                continue
            indent = "  " * depth
            if content:
                lines.append(f"{indent}{marker} {content}".rstrip())
            else:
                lines.append(f"{indent}{marker}".rstrip())
            for extra in extra_blocks:
                for line in extra.splitlines():
                    lines.append(f"{indent}  {line}" if line else "")
            lines.extend(nested_lists)
        return "\n\n" + "\n".join(lines) + "\n\n"

    # -- code -------------------------------------------------------------

    def _code_block(self, container: Tag) -> str:
        pre = (
            container
            if (container.name or "").lower() == "pre"
            else container.find("pre")
        )
        if pre is None:
            return ""
        code = pre.find("code")
        text = (code or pre).get_text()
        if not text.strip():
            return ""
        language = ""
        label = container.find("div", class_="GlO4G") if container is not pre else None
        if label is not None:
            language = _normalize(label.get_text()).split(" ")[0] or ""
        fence = "```"
        while fence in text:
            fence += "`"
        return f"\n\n{fence}{language}\n{text.strip()}\n{fence}\n\n"

    # -- tables -----------------------------------------------------------

    def _table(self, node: Tag) -> str:
        rows: list[list[str]] = []
        for tr in node.find_all("tr"):
            cells = tr.find_all(["th", "td"], recursive=False)
            if not cells:
                continue
            rows.append([self._cell(cell) for cell in cells])
        if not rows:
            return ""
        columns = max(len(row) for row in rows)
        rows = [row + [""] * (columns - len(row)) for row in rows]
        lines = [
            "| " + " | ".join(rows[0]) + " |",
            "| " + " | ".join(["---"] * columns) + " |",
        ]
        for row in rows[1:]:
            lines.append("| " + " | ".join(row) + " |")
        return "\n".join(lines)

    def _cell(self, cell: Tag) -> str:
        text = self.inline_children(cell).strip()
        text = _RX_WS.sub(" ", text)
        text = text.replace("|", r"\|")
        return text


# ---------------------------------------------------------------------------
# Inline helpers
# ---------------------------------------------------------------------------


def _is_template_marker(text: str) -> bool:
    """Google templates leave ``TgQPHd...`` markers in the page text."""
    stripped = text.strip()
    return stripped.startswith(("TgQPHd", "[突显文字"))


def _code_span(node: Tag) -> str:
    text = node.get_text()
    fence = "`"
    while fence in text:
        fence += "`"
    # GFM requires spaces when backticks sit next to the content.
    if text.startswith("`") or text.endswith("`"):
        return f"{fence} {text} {fence}"
    return f"{fence}{text}{fence}"


def _link_from_span(span: Tag) -> str:
    anchor = span.find("a")
    if anchor is None:
        return _normalize(span.get_text(" ", strip=True))
    return _link_md_google(anchor)


def _link_md_google(anchor: Tag) -> str:
    href = (anchor.get("href") or "").strip()
    text = _normalize(anchor.get_text(" ", strip=True))
    if not text:
        return ""
    if not href:
        return text
    if href.startswith(("/goto?url=", "/url?")):
        href = "https://www.google.com" + href
    return f"[{text}]({href})"
