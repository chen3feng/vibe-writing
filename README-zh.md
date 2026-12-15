[English](README.md) | 中文

# vibe-writing

面向 AI 辅助写作的 Python 工具库 —— 抓取、解析、转换网页内容为文章素材。

> *"Vibe writing"（氛围写作）*：你描述想写什么，AI 收集素材并起草，你审阅和润色。
>
> **⚠️ 重要提示**：AI 聊天记录（Gemini、ChatGPT 等）中的内容**可能包含事实错误**。写作前必须对关键事实（人名、时间、数字、技术细节）进行独立核查，不得直接采信聊天记录中的未经确认的陈述。

## 功能特性

- 🔍 **统一聊天抓取器** —— 一个 `fetch()` 调用搞定 Gemini、ChatGPT 等平台，自动识别 URL。
- 📝 **多种输出格式** —— 导出为 Markdown 文本或 JSON，方便下游 AI 处理。
- 🛠️ **命令行 + 库** —— 支持命令行使用，也可在脚本或 AI Agent 中导入调用。
- 🤖 **MCP 服务** —— 通过 [Model Context Protocol](https://modelcontextprotocol.io/) 暴露工具，AI 助手可直接调用。
- 📋 **AI Skill** —— 包含 [`SKILL.md`](SKILL.md) 描述文件，AI 助手可自动发现和使用工具。
- ✍️ **写作风格指南** —— 见 [`WRITING_STYLE.md`](WRITING_STYLE.md)，供 AI 辅助写作时模仿个人风格。

## 支持的平台

| 平台 | URL 格式 | 状态 |
|------|----------|------|
| Gemini | `gemini.google.com/share/...` / `g.co/gemini/share/...` | ✅ |
| ChatGPT | `chatgpt.com/share/...` / `chat.openai.com/share/...` | ✅ |
| 豆包 (Doubao) | `www.doubao.com/thread/...` | ✅ |
| Google AI Mode | `share.google/aimode/...` | ✅ |

## 快速开始

如果没有 python，先安装：

```
# Windows
winget install -e --id Python.Python
```

安装 [uv](https://docs.astral.sh/uv/getting-started/installation/)

```bash
# 用 uv 安装依赖
uv sync

# 安装浏览器（仅首次需要）
uv run python -m playwright install chromium

# 抓取任意 AI 聊天分享链接（自动识别平台）
uv run vibe-fetch https://chatgpt.com/share/xxx -o output.txt
uv run vibe-fetch https://gemini.google.com/share/xxx -o output.txt

# 输出为 JSON
uv run vibe-fetch https://chatgpt.com/share/xxx -f json -o output.json

# 同时下载正文图片，Markdown 中的图片链接会改成本地路径
uv run vibe-fetch https://chatgpt.com/share/xxx \
  --assets-dir data/my-chat-assets -o data/my-chat.txt
```

表格、列表、代码块和图片都会保留为 GitHub 风格的 Markdown。如果页面或图片
CDN 需要走代理，加 `--proxy`（或设置 `$HTTPS_PROXY`）。

## 作为库使用

```python
from vibe_writing import fetch, format_as_text

# 一个调用搞定 —— 自动识别 Gemini、ChatGPT 等
turns = fetch("https://chatgpt.com/share/xxx")
print(format_as_text(turns))

# Gemini 也一样
turns = fetch("https://gemini.google.com/share/xxx")

# 查看支持的平台
from vibe_writing import supported_platforms
print(supported_platforms())
```

### 进阶：使用平台特定的解析器

```python
from vibe_writing import fetch_rendered_html, parse_gemini_html, parse_chatgpt_html, parse_doubao_html, parse_google_aimode_html

html = fetch_rendered_html(url, wait_seconds=10)
turns = parse_gemini_html(html)   # 或 parse_chatgpt_html(html) / parse_doubao_html(html) / parse_google_aimode_html(html)
```

## 命令行参考

```
vibe-fetch <url> [选项]

选项：
  -o, --output FILE        输出文件路径（默认：标准输出）
  -f, --format {text,json} 输出格式（默认：text）
  --wait SECONDS           等待 JS 渲染的秒数（默认：8）
  --save-html FILE         同时保存渲染后的 HTML（用于调试/缓存）
  --assets-dir DIR         下载正文图片到该目录
  --proxy URL              浏览器和图片下载使用的 HTTP(S) 代理
```

## MCP 服务

vibe-writing 通过 [MCP（Model Context Protocol）](https://modelcontextprotocol.io/) 暴露工具，
AI 助手（Cursor、Claude Desktop 等）可以直接调用。

### 启动服务

```bash
uv run vibe-mcp
```

### 在 IDE 中配置

添加到 `.cursor/mcp.json`（或等效配置）：

```json
{
  "mcpServers": {
    "vibe-writing": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/vibe-writing", "vibe-mcp"]
    }
  }
}
```

### 可用的 MCP 工具

| 工具 | 说明 |
|------|------|
| `fetch_chat(url, format?, wait?, assets_dir?)` | 抓取 AI 聊天分享链接的对话内容 |
| `list_platforms()` | 列出支持的平台和 URL 格式 |

详见 [`SKILL.md`](SKILL.md)。

## 项目结构

```
├── src/vibe_writing/
│   ├── __init__.py          # 公开 API 导出
│   ├── fetch.py             # 统一入口：自动识别 & 分发
│   ├── fetch_gemini.py      # Gemini 对话抓取与解析
│   ├── fetch_chatgpt.py     # ChatGPT 对话抓取与解析
│   ├── fetch_doubao.py      # 豆包对话抓取与解析
│   ├── fetch_google_aimode.py  # Google AI Mode 分享页抓取与解析
│   ├── mcp_server.py        # MCP 服务 —— AI 助手集成
│   ├── _browser.py          # 共享的无头浏览器工具
│   ├── _markdown.py         # HTML → Markdown（表格、列表、代码、图片）
│   ├── _assets.py           # 正文图片收集与下载
│   ├── _format.py           # 共享的格式化工具
│   └── py.typed             # PEP 561 类型标记
├── SKILL.md                 # AI Skill 描述文件
├── articles/                # 生成的文章
├── data/                    # 缓存的原始数据
├── pyproject.toml           # 项目配置（uv / hatch）
├── README.md                # English docs
└── README-zh.md             # 中文文档
```

## 开发

```bash
uv sync
uv run ruff check src/
uv run pytest
```

## 许可证

MIT
