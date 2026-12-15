"""vibe-writing: AI-friendly tools for vibe writing."""

from vibe_writing._browser import fetch_rendered_html
from vibe_writing._format import format_as_json, format_as_text
from vibe_writing.fetch import fetch, supported_platforms
from vibe_writing.fetch_chatgpt import parse_chatgpt_html
from vibe_writing.fetch_doubao import parse_doubao_html
from vibe_writing.fetch_gemini import parse_gemini_html
from vibe_writing.fetch_google_aimode import parse_google_aimode_html

__all__ = [
    "fetch",
    "fetch_rendered_html",
    "format_as_json",
    "format_as_text",
    "parse_chatgpt_html",
    "parse_doubao_html",
    "parse_gemini_html",
    "parse_google_aimode_html",
    "supported_platforms",
]
