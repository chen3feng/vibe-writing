"""Unit tests for vibe-writing core functionality.

These tests cover the pure-logic parts of the library (formatting, URL
detection, HTML parsing) without requiring network access or a browser.
"""

from __future__ import annotations

import json

import pytest

from vibe_writing._format import format_as_json, format_as_text
from vibe_writing._markdown import element_to_markdown
from vibe_writing.fetch import _detect_platform, fetch, supported_platforms
from vibe_writing.fetch_chatgpt import is_chatgpt_url, parse_chatgpt_html
from vibe_writing.fetch_doubao import is_doubao_url, parse_doubao_html
from vibe_writing.fetch_gemini import is_gemini_url, parse_gemini_html
from vibe_writing.fetch_google_aimode import (
    is_google_aimode_url,
    parse_google_aimode_html,
)

# ---------------------------------------------------------------------------
# format helpers
# ---------------------------------------------------------------------------

SAMPLE_TURNS = [
    {"role": "user", "text": "Hello"},
    {"role": "model", "text": "Hi there!"},
    {"role": "user", "text": "How are you?"},
    {"role": "model", "text": "I'm doing well, thanks!"},
]


class TestFormatAsText:
    def test_basic(self):
        result = format_as_text(SAMPLE_TURNS)
        assert "## Q1: Hello" in result
        assert "Hi there!" in result
        assert "## Q2: How are you?" in result
        assert "I'm doing well, thanks!" in result

    def test_empty(self):
        assert format_as_text([]) == ""

    def test_separator(self):
        result = format_as_text(SAMPLE_TURNS)
        assert "---" in result

    def test_question_numbering(self):
        result = format_as_text(SAMPLE_TURNS)
        assert "Q1:" in result
        assert "Q2:" in result
        assert "Q3:" not in result

    def test_rich_question_on_own_line(self):
        turns = [
            {"role": "user", "text": "### [A link](https://example.com)\n\nFollow-up?"},
            {"role": "model", "text": "Answer"},
        ]
        result = format_as_text(turns)
        assert "## Q1:\n\n### [A link](https://example.com)" in result
        assert "## Q1: ###" not in result

    def test_unknown_role(self):
        turns = [{"role": "unknown", "text": "raw content"}]
        result = format_as_text(turns)
        assert "raw content" in result
        assert "##" not in result


class TestFormatAsJson:
    def test_roundtrip(self):
        result = format_as_json(SAMPLE_TURNS)
        parsed = json.loads(result)
        assert parsed == SAMPLE_TURNS

    def test_empty(self):
        result = format_as_json([])
        assert json.loads(result) == []

    def test_unicode(self):
        turns = [{"role": "user", "text": "你好世界"}]
        result = format_as_json(turns)
        assert "你好世界" in result  # ensure_ascii=False


# ---------------------------------------------------------------------------
# Platform detection
# ---------------------------------------------------------------------------


class TestDetectPlatform:
    @pytest.mark.parametrize(
        "url,expected",
        [
            ("https://gemini.google.com/share/abc123", "gemini"),
            ("https://g.co/gemini/share/abc123", "gemini"),
            ("https://chatgpt.com/share/abc123", "chatgpt"),
            ("https://chat.openai.com/share/abc123", "chatgpt"),
            ("https://www.doubao.com/thread/abc123", "doubao"),
            ("https://doubao.com/thread/abc123", "doubao"),
            ("https://share.google/aimode/judaJuOBjbEsk7HX6", "google_aimode"),
            (
                "https://www.google.com/share.google?q=aimode/judaJuOBjbEsk7HX6",
                "google_aimode",
            ),
        ],
    )
    def test_known_platforms(self, url, expected):
        assert _detect_platform(url) == expected

    @pytest.mark.parametrize(
        "url",
        [
            "https://example.com/share/abc",
            "https://google.com",
            "not-a-url",
            "",
        ],
    )
    def test_unknown(self, url):
        assert _detect_platform(url) == "unknown"

    def test_gemini_without_share_path(self):
        assert _detect_platform("https://gemini.google.com/app") == "unknown"

    def test_chatgpt_without_share_path(self):
        assert _detect_platform("https://chatgpt.com/chat/abc") == "unknown"


class TestSupportedPlatforms:
    def test_returns_list(self):
        result = supported_platforms()
        assert isinstance(result, list)
        assert len(result) >= 3

    def test_structure(self):
        for p in supported_platforms():
            assert "name" in p
            assert "hosts" in p
            assert "url_pattern" in p
            assert isinstance(p["hosts"], list)

    def test_platform_names(self):
        names = {p["name"] for p in supported_platforms()}
        assert "Gemini" in names
        assert "ChatGPT" in names
        assert "Doubao" in names


# ---------------------------------------------------------------------------
# URL helpers (per-platform modules)
# ---------------------------------------------------------------------------


class TestUrlHelpers:
    def test_gemini_urls(self):
        assert is_gemini_url("https://gemini.google.com/share/abc")
        assert is_gemini_url("https://g.co/gemini/share/abc")
        assert not is_gemini_url("https://chatgpt.com/share/abc")
        assert not is_gemini_url("https://gemini.google.com/app")

    def test_chatgpt_urls(self):
        assert is_chatgpt_url("https://chatgpt.com/share/abc")
        assert is_chatgpt_url("https://chat.openai.com/share/abc")
        assert not is_chatgpt_url("https://gemini.google.com/share/abc")
        assert not is_chatgpt_url("https://chatgpt.com/chat/abc")

    def test_doubao_urls(self):
        assert is_doubao_url("https://www.doubao.com/thread/abc")
        assert is_doubao_url("https://doubao.com/thread/abc")
        assert not is_doubao_url("https://chatgpt.com/share/abc")
        assert not is_doubao_url("https://www.doubao.com/chat/abc")

    def test_google_aimode_urls(self):
        assert is_google_aimode_url("https://share.google/aimode/abc123")
        assert is_google_aimode_url(
            "https://www.google.com/share.google?q=aimode/abc123"
        )
        assert not is_google_aimode_url("https://gemini.google.com/share/abc")
        assert not is_google_aimode_url("https://share.google/other/abc")


# ---------------------------------------------------------------------------
# Gemini HTML parser
# ---------------------------------------------------------------------------


class TestParseGeminiHtml:
    def test_basic_conversation(self):
        html = """
        <html><body>
            <div class="query-text">You said: What is Python?</div>
            <div class="markdown-main-panel">Python is a programming language.</div>
            <div class="query-text">Tell me more</div>
            <div class="markdown-main-panel">It was created by Guido van Rossum.</div>
        </body></html>
        """
        turns = parse_gemini_html(html)
        assert len(turns) == 4
        assert turns[0]["role"] == "user"
        assert turns[0]["text"] == "What is Python?"  # "You said:" stripped
        assert turns[1]["role"] == "model"
        assert "programming language" in turns[1]["text"]
        assert turns[2]["role"] == "user"
        assert turns[2]["text"] == "Tell me more"
        assert turns[3]["role"] == "model"

    def test_empty_html(self):
        turns = parse_gemini_html("<html><body></body></html>")
        assert turns == []

    def test_fallback_body_text(self):
        html = "<html><body>Some raw content here</body></html>"
        turns = parse_gemini_html(html)
        assert len(turns) == 1
        assert turns[0]["role"] == "unknown"
        assert "raw content" in turns[0]["text"]

    def test_you_said_prefix_stripped(self):
        html = """
        <html><body>
            <div class="query-text">You said: Hello world</div>
            <div class="markdown-main-panel">Response</div>
        </body></html>
        """
        turns = parse_gemini_html(html)
        assert turns[0]["text"] == "Hello world"

    def test_mismatched_counts(self):
        """If queries > panels, only matched pairs are returned."""
        html = """
        <html><body>
            <div class="query-text">Q1</div>
            <div class="markdown-main-panel">A1</div>
            <div class="query-text">Q2 (no answer)</div>
        </body></html>
        """
        turns = parse_gemini_html(html)
        assert len(turns) == 2  # Only Q1+A1


# ---------------------------------------------------------------------------
# ChatGPT HTML parser
# ---------------------------------------------------------------------------


class TestParseChatgptHtml:
    def test_next_data_json(self):
        """Parse from __NEXT_DATA__ JSON blob."""
        mapping = {
            "root": {
                "message": None,
                "parent": None,
                "children": ["msg1"],
            },
            "msg1": {
                "message": {
                    "content": {"content_type": "text", "parts": ["What is AI?"]},
                    "author": {"role": "user"},
                },
                "parent": "root",
                "children": ["msg2"],
            },
            "msg2": {
                "message": {
                    "content": {
                        "content_type": "text",
                        "parts": ["AI stands for Artificial Intelligence."],
                    },
                    "author": {"role": "assistant"},
                },
                "parent": "msg1",
                "children": [],
            },
        }
        data = {
            "props": {"pageProps": {"serverResponse": {"data": {"mapping": mapping}}}}
        }
        html = f"""
        <html><body>
            <script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script>
        </body></html>
        """
        turns = parse_chatgpt_html(html)
        assert len(turns) == 2
        assert turns[0]["role"] == "user"
        assert "What is AI?" in turns[0]["text"]
        assert turns[1]["role"] == "model"
        assert "Artificial Intelligence" in turns[1]["text"]

    def test_dom_fallback(self):
        """Parse from DOM when no __NEXT_DATA__."""
        html = """
        <html><body>
            <div data-message-author-role="user">What is Python?</div>
            <div data-message-author-role="assistant">A programming language.</div>
        </body></html>
        """
        turns = parse_chatgpt_html(html)
        assert len(turns) == 2
        assert turns[0]["role"] == "user"
        assert turns[1]["role"] == "model"

    def test_dom_preserves_tables(self):
        html = """
        <html><body>
            <div data-message-author-role="assistant">
              <p>Comparison:</p>
              <table>
                <tr><th>Tech</th><th>Goal</th></tr>
                <tr><td>Quantization</td><td>Compression</td></tr>
              </table>
            </div>
        </body></html>
        """
        turns = parse_chatgpt_html(html)
        assert len(turns) == 1
        assert "| Tech | Goal |" in turns[0]["text"]
        assert "| Quantization | Compression |" in turns[0]["text"]

    def test_empty_html(self):
        turns = parse_chatgpt_html("<html><body></body></html>")
        assert turns == []


# ---------------------------------------------------------------------------
# Rich-text Markdown converter
# ---------------------------------------------------------------------------


class TestElementToMarkdown:
    def test_table_preserved(self):
        html = """
        <div data-message-author-role="assistant">
          <p>Before</p>
          <table>
            <tr><th>Name</th><th>Role</th></tr>
            <tr><td>Alice</td><td>Engineer</td></tr>
          </table>
        </div>
        """
        from bs4 import BeautifulSoup

        element = BeautifulSoup(html, "html.parser").select_one(
            "[data-message-author-role]"
        )
        markdown = element_to_markdown(element)
        assert "| Name | Role |" in markdown
        assert "| --- | --- |" in markdown
        assert "| Alice | Engineer |" in markdown

    def test_lists_and_code_block(self):
        html = """
        <div data-message-author-role="assistant">
          <ul><li>one</li><li>two</li></ul>
          <pre><code class="language-cpp">int main() {}</code></pre>
        </div>
        """
        from bs4 import BeautifulSoup

        element = BeautifulSoup(html, "html.parser").select_one(
            "[data-message-author-role]"
        )
        markdown = element_to_markdown(element)
        assert "- one" in markdown
        assert "- two" in markdown
        assert "```cpp" in markdown
        assert "int main() {}" in markdown

    def test_content_images_kept_favicons_dropped(self):
        html = """
        <div data-message-author-role="assistant">
          <p>Text</p>
          <img src="https://example.com/diagram.png" alt="diagram">
          <img src="https://www.google.com/s2/favicons?domain=x&sz=32" alt="">
        </div>
        """
        from bs4 import BeautifulSoup

        element = BeautifulSoup(html, "html.parser").select_one(
            "[data-message-author-role]"
        )
        markdown = element_to_markdown(element)
        assert "![diagram](https://example.com/diagram.png)" in markdown
        assert "favicons" not in markdown

    def test_image_map_rewrites_links(self):
        html = """
        <div data-message-author-role="assistant">
          <img src="https://cdn.example.com/a.png" alt="a">
        </div>
        """
        from bs4 import BeautifulSoup

        element = BeautifulSoup(html, "html.parser").select_one(
            "[data-message-author-role]"
        )
        markdown = element_to_markdown(
            element, image_map={"https://cdn.example.com/a.png": "assets/a.png"}
        )
        assert "![a](assets/a.png)" in markdown


# ---------------------------------------------------------------------------
# Doubao HTML parser
# ---------------------------------------------------------------------------


class TestParseDoubaoHtml:
    def test_message_items(self):
        html = """
        <html><body>
            <div class="message-item justify-end">Hello</div>
            <div class="message-item">Hi! How can I help?</div>
            <div class="message-item justify-end">Tell me a joke</div>
            <div class="message-item">Why did the chicken cross the road?</div>
        </body></html>
        """
        turns = parse_doubao_html(html)
        assert len(turns) == 4
        assert turns[0] == {"role": "user", "text": "Hello"}
        assert turns[1] == {"role": "model", "text": "Hi! How can I help?"}
        assert turns[2] == {"role": "user", "text": "Tell me a joke"}
        assert turns[3]["role"] == "model"

    def test_empty_html(self):
        turns = parse_doubao_html("<html><body></body></html>")
        assert turns == []

    def test_fallback_body_text(self):
        html = "<html><body>Some doubao content</body></html>"
        turns = parse_doubao_html(html)
        assert len(turns) == 1
        assert turns[0]["role"] == "unknown"


# ---------------------------------------------------------------------------
# Google AI Mode HTML parser
# ---------------------------------------------------------------------------

AIMODE_TURN_HTML = """
<div data-scope-id="turn">
  <div class="ilZyRc R7mRQb">
    <h2 class="iMqumd">您说：什么是 STE？</h2>
    <div class="tbIZh"><div class="sUKAcb">什么是 STE？</div></div>
  </div>
  <div>
    <div class="Zkbeff">
      <h3 class="MheKwc">AI 模式针对“什么是 STE？”的回复</h3>
      <div class="pWvJNd">
        <div class="mZJni">
          <div style="display: contents">
            <div class="n6owBd awi2gc"><strong>STE</strong> 是简化技术英语。</div>
            <div role="heading" aria-level="3">规则</div>
            <div class="n6owBd awi2gc">用 <code>do not</code> 替代缩略词。</div>
            <ul class="XSq4R">
              <li><span class="iNqyIf"><strong>短句。</strong> 每句不超过 20 词。</span></li>
              <li><span class="iNqyIf">一词一义。</span></li>
            </ul>
            <div class="BpxUDf aiModeUiCodeBlock__Container">
              <div><div class="rq1a2"><div class="a2TNg"><div class="GlO4G">bash</div></div><div class="PGvq2d"><pre><code>vale sync</code></pre></div></div>
              <div class="iMHp6c"><div class="ZIumpf">请谨慎使用此类代码。</div></div></div>
            </div>
            <table class="nOQsj">
              <tr><th>避免</th><th>替换</th></tr>
              <tr><td>utilize</td><td>use</td></tr>
            </table>
            <div class="n6owBd awi2gc">答得好 答得不好 详细信息</div>
          </div>
        </div>
      </div>
    </div>
  </div>
</div>
"""


class TestParseGoogleAimodeHtml:
    def test_basic_turn(self):
        turns = parse_google_aimode_html(
            f"<html><body>{AIMODE_TURN_HTML}</body></html>"
        )
        assert len(turns) == 2
        assert turns[0] == {"role": "user", "text": "什么是 STE？"}
        assert turns[1]["role"] == "model"

    def test_answer_markdown(self):
        html = f"<html><body>{AIMODE_TURN_HTML}</body></html>"
        turns = parse_google_aimode_html(html)
        answer = turns[1]["text"]
        assert "**STE** 是简化技术英语。" in answer
        assert "### 规则" in answer
        assert "- **短句。** 每句不超过 20 词。" in answer
        assert "```bash\nvale sync\n```" in answer
        assert "| 避免 | 替换 |" in answer
        assert "| utilize | use |" in answer
        assert "请谨慎使用此类代码" not in answer
        assert "答得好" not in answer

    def test_multi_turn(self):
        html = f"<html><body>{AIMODE_TURN_HTML}{AIMODE_TURN_HTML}</body></html>"
        turns = parse_google_aimode_html(html)
        assert len(turns) == 4
        assert [t["role"] for t in turns] == ["user", "model", "user", "model"]

    def test_empty_html(self):
        assert parse_google_aimode_html("<html><body></body></html>") == []

    def test_fallback_body_text(self):
        turns = parse_google_aimode_html(
            "<html><body>unusual traffic notice</body></html>"
        )
        assert len(turns) == 1
        assert turns[0]["role"] == "unknown"
        assert "unusual traffic" in turns[0]["text"]


# ---------------------------------------------------------------------------
# fetch() dispatch — ValueError for unknown URLs
# ---------------------------------------------------------------------------


class TestFetchDispatch:
    def test_unknown_url_raises(self):
        with pytest.raises(ValueError, match="Unsupported"):
            fetch("https://example.com/not-a-chat")


# ---------------------------------------------------------------------------
# MCP server module
# ---------------------------------------------------------------------------


class TestMcpServer:
    def test_import(self):
        from vibe_writing.mcp_server import fetch_chat, list_platforms, mcp

        assert mcp.name == "vibe-writing"
        assert callable(fetch_chat)
        assert callable(list_platforms)

    def test_list_platforms_tool(self):
        from vibe_writing.mcp_server import list_platforms

        result = list_platforms()
        parsed = json.loads(result)
        assert isinstance(parsed, list)
        assert len(parsed) >= 3


# ---------------------------------------------------------------------------
# Public API exports
# ---------------------------------------------------------------------------


class TestPublicApi:
    def test_all_exports(self):
        import vibe_writing

        for name in [
            "fetch",
            "supported_platforms",
            "format_as_text",
            "format_as_json",
            "fetch_rendered_html",
            "parse_gemini_html",
            "parse_chatgpt_html",
            "parse_doubao_html",
        ]:
            assert hasattr(vibe_writing, name), f"Missing export: {name}"

    def test_all_attribute(self):
        import vibe_writing

        assert isinstance(vibe_writing.__all__, list)
        assert len(vibe_writing.__all__) >= 8
