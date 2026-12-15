# 需求文档：AI Coding 自动 Code Review 闭环

> **TL;DR**：希望 Implementer 完成修改后，自动用另一个模型家族的独立 Reviewer 审查，Findings 自动回到 Implementer 修复，冲突交人工仲裁。调研确认：本地触发（Stop Hook / 会话消息接口）技术上可行但需要多套 Agent 适配且会拖慢本地会话；现成工具（ProPR、OpenQodex）都不支持私有 GitLab 或完整闭环。**第一期以 GitLab MR Pipeline 为自动触发点**，复用现有 `mr-review` 规则，产出结构化 Findings 与 MR 产物；本地 Hook 触发和自动回传放第二期。

素材来源：两份 ChatGPT 分享对话经 `vibe-fetch` 抓取、清洗后存为 `data/chatgpt-ai-code-review.txt` 与 `data/chatgpt-ai-code-review-2.txt`（第二份是同一会话的续段，开头重复第一份末尾）。原文中的工具能力、API、版本等陈述已按官方文档和仓库逐条核查，出入见「调研」末节。

---

## 一、问题背景

### 1.1 现状

- 日常用 AI coding：Implementer 在一个会话里改代码、跑测试，结束后由人决定是否提交 MR。
- 已有手工的跨模型审查：`~/.claude/agents/mr-review.md` 定义了不同模型家族（`anexto-responses/gpt-5.4`）的 `mr-review` agent。它只读 `git diff <base>...HEAD`，输出 P0/P1/P2，只有 P0 阻断合并；diff 超过 800 行或 40 个文件时先输出 size warning。
- 痛点：审查靠人记得发起；Findings 靠人复制回 Implementer 会话；Implementer 与 Reviewer 的往返没有轮次上限，也没有冲突升级机制。

### 1.2 目标

一句话：**保留现有 Implementer 和工作习惯，在它完成一轮修改后自动做独立审查，把意见结构化地送回它修复，只在冲突时找人。**

| 编号 | 需求 | 优先级 |
|------|------|--------|
| R1 | 自动触发：Implementer 产出新 diff 后无需手动命令即开始审查 | P0 |
| R2 | 独立审查：Reviewer 使用不同模型家族、全新上下文；不读 Implementer 的对话历史；多个 Reviewer 互相看不到结果 | P0 |
| R3 | 结构化输出：Finding 带文件、行号、严重度、证据和触发场景，可机器解析 | P0 |
| R4 | 自动反馈：Findings 回到 Implementer，由它判断、修复、重跑测试 | P1 |
| R5 | 有限循环：自动修复最多 2–3 轮，之后必须停下来 | P0 |
| R6 | 人工仲裁：双方对行为或设计意图有分歧、Reviewer 失败或结果不完整时暂停并通知人；不允许静默 PASS | P0 |
| R7 | 可追踪：记录 review_id、base/head SHA、模型与 prompt 版本、Finding 状态 | P1 |
| R8 | 不替确定性检查兜底：编译、单测、lint、静态分析、Sanitizer 照常单独跑 | P0 |

### 1.3 非目标

- 不做多数投票式裁决。Reviewer 和 Implementer 都可能犯错，裁决依据是代码证据、测试结果和项目规则。
- Reviewer 不拥有改代码的权限，修复只由 Implementer 或人来做。
- 不改变现有合并门槛：CI 全绿 + `mr-health` 无红旗；AI Review 结论不是批准（GitLab CE 没有强制审批规则）。
- 不替代 whitebox 安全扫描，也不为其缺记录而阻塞流程。
- 第一期不做 Web UI、数据库和任务编排平台。

### 1.4 约束与现状条件

- 代码托管以私有化 GitLab 为主（本机 `glab` 已登录 `repo.advai.net`）；GitHub 为辅。
- 本机已安装 `opencode` v2.5.1、`glab`、`gh`；`codex`、`claude`、`gemini` 不在 PATH 上，需要时单独安装并登录。
- CI Runner 能否访问各模型 API、用哪套凭据和额度，尚未确认（见开放问题）。
- Fork/非保护分支流水线拿不到 Protected Variables，不能把 API Key 暴露给不可信代码。

---

## 二、调研

### 2.1 现成工具核查

| 项目 | 许可 / 热度 | 做法 | 和本需求的差距 |
|------|-------------|------|----------------|
| [ProPR](https://github.com/integry/propr) | Apache-2.0，57 star，0.9.4 | 自托管 Docker，拉 Issue 起任务：Agent 在隔离 worktree 实现 → 开 PR；`/review`、`/fix`、`/ultrafix` 循环审查修复后交人合并 | **仅支持 GitHub**（官方明确不支持 GitLab/Bitbucket）；自己管理 Agent 会话，不监视本地已有会话；仅 Linux amd64 原生镜像 |
| [OpenQodex](https://github.com/openqodex/openqodex) | Apache-2.0，约 1.6k star，pre-1.0 | 独立 Reviewer 审改动；22 个扫描器；证据核对 + verifier 复核；Push Gate 默认警告、可配阻断；输出 md/json/sarif/html | 由 Agent 按 Skill 主动调用 `openqodex review`；**不监视线程/会话完成事件**，Push Hook 只检查是否已有 review；Reviewer 只能用 Claude Code/Codex/Antigravity；代码关系图不含 C++；`review --all` 需要 Claude Code 或 Codex |
| [crbuddy](https://github.com/cozuya/crbuddy) | MIT，3 star | 并行跑 Claude Code、Codex CLI、Gemini CLI 三条独立审查通道，互不可见，汇成 `CODE-REVIEW-HANDOFF.md` | 没有自动触发；只做汇总，不回传 Implementer |
| [PR-Agent](https://github.com/The-PR-Agent/pr-agent) | 社区维护（Qodo 早期项目），约 17k star | 支持 GitHub/GitLab/Bitbucket/Azure/Gitea，多模型 via LiteLLM | 偏 PR 评论机器人，不是闭环控制器；可借鉴其 GitLab 集成和展示层 |

结论：没有现成工具同时覆盖「私有 GitLab + 自动触发 + 独立 Reviewer + 回传原 Implementer + 人工仲裁」。ProPR 闭环最完整但不支持 GitLab；OpenQodex 的 Review Engine 和证据核验最值得借鉴，但缺触发和回传。

### 2.2 Coding Agent 自动触发与回传能力

| Agent | 触发机制（已核实） | 结果回传（已核实） | 限制 |
|-------|-------------------|-------------------|------|
| Claude Code | `Stop`/`SubagentStop` 等 Hook；[Stop Hook 输入](https://code.claude.com/docs/en/hooks)含 `stop_hook_active`、`last_assistant_message`、`background_tasks`、`session_crons`；可返回 `decision: "block"` + `reason`，或 `hookSpecificOutput.additionalContext` 让会话继续 | 跨会话消息（v2.1.224+）：会话绑定本机 Unix socket，Hook/Bash 里通过 `CLAUDE_CODE_MESSAGING_SOCKET` 投递；或由 Claude 用 `ListAgents`/`SendMessage`；云端可用 `claude -p "..." --cloud <SESSION_ID>` 排队消息 | Stop Hook 连续续跑有 8 次上限（`CLAUDE_CODE_STOP_HOOK_BLOCK_CAP` 可调）；command Hook 默认超时 600 秒；外部往 socket 投递受 `crossSessionInbound`（accept/hold/refuse）约束，投递时会消耗额度 |
| Codex CLI | `codex review --base <branch>` / `--commit <sha>` 非交互审查；`.codex/hooks.json` 或 `config.toml` 的 `[hooks]`；Stop Hook 返回 `{"decision":"block","reason":"..."}` 会生成新的 continuation prompt 继续跑 | `codex queue --thread <SESSION_ID> --message "..."`（可加 `--resume`）；`codex resume` | Hook 只支持 `command` 与 `mcp_tool`，`prompt`/`agent` handler 会被跳过；项目级 `.codex` 仅在受信任项目生效 |
| OpenCode | Plugin 系统：`.opencode/plugins/` 下插件 `ctx.event.subscribe` 订阅 `session.idle`、`session.status`、`session.execution.*` 等事件 | Server API `POST /api/session/{id}/prompt`（入队即返回，不等完成）；`prompt` 后可等 `/api/experimental/session/:id/wait` 或 `session.execution.*` 事件 | 需要运行 OpenCode server；本机已装 v2.5.1 |
| Gemini CLI | `AfterAgent`（Agent 循环结束时）可 Retry / Halt；另有 `BeforeAgent`、`SessionStart`、`SessionEnd` 等 | 无专门的运行中会话注入接口，需外部脚本配合 | 未在本机安装 |

### 2.3 对原始对话的关键纠正

- **「Claude Code 本地 CLI 不能向任意本地活动会话投递消息」——不准确。** 官方文档明确：每个开启跨会话消息的会话绑定本机 Unix socket，Hook 和 Bash 能拿到 `CLAUDE_CODE_MESSAGING_SOCKET`，脚本可以往会话投递；会话空闲时该消息会开启新一轮。约束是消息到达受 `crossSessionInbound` 控制，且消息不能代替用户批准权限。
- **GitLab 审查范围变量有两个，别混用。** `CI_MERGE_REQUEST_DIFF_BASE_SHA` 是 MR diff 的 base，适合对齐评审人看到的 diff；合并结果流水线里它可能包含其他 MR 的改动。`CI_MERGE_REQUEST_PIPELINE_BASE_SHA` 才是「只含本 MR 改动」的 base，但截至核查是实验特性（GitLab 19.7，默认关闭的 feature flag）。默认选前者，并在文档里注明这个差异。
- **ProPR 可以私有化部署，但不支持私有化 GitLab。** 这是两个不同能力，不要混淆。
- **OpenQodex 不是完整闭环控制器。** 它没有「监视会话完成 → 自动启动 Review」的机制，把它的能力当成全自动闭环会落空。
- 原对话提到的 CodeRabbit / Qodo / Greptile 等 SaaS 未逐一核查，本文不据此做选型。

---

## 三、参考设计

### 3.1 触发点选择：先 MR，再本地 Hook

两个触发点都能实现，难度差在「会话感知」和「回传通道」：

- **本地 Hook 自动触发**（Claude Code Stop / Codex Stop / OpenCode `session.idle`）：能自动发生，但要把审查塞进会话生命周期。Stop Hook 阻塞等待时受 600 秒超时限制；Agent 可能在一次任务里多次 Stop，需要防抖和 diff hash 去重；跨三个 Agent 要维护三套 Adapter；且每个 Runner/开发机要装并登录至少厂外模型 CLI。
- **MR 自动触发**（GitLab `merge_request_event`）：一次配置对所有人生效；diff 快照天然是 base/head SHA；结果留在 MR 和 Pipeline；不依赖任何 Agent 厂商的 Hook 语义。代价是反馈延迟到 push 之后，不是「改完立即审」。

既然可以接受 MR 发起后的自动审查，**第一期用 MR Pipeline**，把 Review Engine 做成与触发点无关的 CLI；本地 `ai-review local` 作为手动入口，Hook 自动触发在第二期接入。

### 3.2 总体架构

```text
Implementer (Claude Code / Codex / OpenCode / 人)
        │  git push / 创建或更新 MR
        ▼
GitLab MR Pipeline ($CI_PIPELINE_SOURCE == "merge_request_event")
        │
        ▼
ai-review CLI（Review Engine，与触发点、托管平台解耦）
  ├─ 1. Snapshot：base = CI_MERGE_REQUEST_DIFF_BASE_SHA，head = CI_COMMIT_SHA
  ├─ 2. Context：diff + 改动文件 + 必要调用方 + REVIEW.md 规则
  ├─ 3. Reviewers：并行调用不同模型家族的 CLI（只读临时快照）
  ├─ 4. Normalize：原始输出 → Finding JSON
  ├─ 5. Validate：Schema 检查、去重、证据核对（文件/行号存在、属于本 diff）
  └─ 6. Gate：P0 失败；P1/P2 记录
        │
        ├─ Artifacts: review.json / review.md / 各 Reviewer 原始输出
        └─ 可选：GitLab Discussions API 发行内评论（经 Validator 确认真实后才发）
        ▼
MR 页面：CI 状态 + 产物 + 人工判断（Review 不是 Approval）
```

### 3.3 Finding 数据模型

直接沿用现有 `mr-review` 的 P0/P1/P2 语义，保持已有 prompt 和习惯可用：

| 严重度 | 含义 | Gate |
|--------|------|------|
| P0 | 真实输入下出现错误结果、数据损坏或崩溃 | 使 MR Pipeline 失败 |
| P1 | 特定条件下失败，或明显增加维护成本 | 记录/警告，不阻断 |
| P2 | 可选建议 | 仅报告 |

```json
{
  "schema_version": "1.0",
  "review_id": "20261215-abc1234",
  "base_sha": "…",
  "head_sha": "…",
  "diff_hash": "…",
  "reviewer": "mr-review-gpt-5.4",
  "model": "anexto-responses/gpt-5.4",
  "prompt_version": "mr-review@2026-12",
  "findings": [
    {
      "id": "F001",
      "severity": "P0",
      "category": "correctness",
      "file": "src/worker.cpp",
      "line": 125,
      "end_line": 128,
      "title": "Potential use-after-free",
      "trigger": "Callback outlives its owning connection; … -> crash",
      "evidence": "…",
      "suggested_fix": "…",
      "verification": "validated"
    }
  ]
}
```

`verification` 取值：`unverified` / `validated` / `rejected`。**只有 `validated` 的 P0 才触发 Gate 失败**，避免 Reviewer 幻觉卡住所有人。

### 3.4 Reviewer 与隔离

- 至少两个不同模型家族；第一期可以一个 Reviewer 先跑通，配置里留列表，后续加第二个。目标形态：Reviewer A 查正确性/并发/生命周期，Reviewer B 查架构/接口/测试/安全，用不同 prompt。
- 每个 Reviewer 在独立只读临时目录（`git worktree add --detach` 或 CI 的只读 checkout）上运行，只看 base/head diff 与仓库上下文，不读 Implementer 对话历史，不共享 Reviewer 间结果。
- Reviewer 禁止写工作区、禁止拿部署/生产凭据；CI 用 Protected Variables，Fork/非保护分支不曝光密钥。
- 问题发现交给 Reviewer，修复交给 Implementer，不混职责。

### 3.5 规则来源

以仓库根目录 `REVIEW.md` 为项目级规则（C++/Linux 专项：UB、生命周期、data race、fd/EINTR、锁顺序；测试：断言锁可观察行为、不许删断言或加 skip）。现有 `~/.claude/agents/mr-review.md` 的提示词可平移为默认规则模板；项目 `REVIEW.md` 覆盖默认规则，规则不写死在代码里。

### 3.6 反馈与人工仲裁（第二期）

状态机与冲突定义沿用对话中的设计：

```text
Implementing → Reviewing → Approved
                  │  ├── Fixing → ReReview → Approved / Reviewing / HumanReview
                  │  └── HumanReview（Reviewer 异常、结果不完整、多轮冲突）
HumanReview → Fixing 或 Approved（人工接受风险）
```

| 情况 | 处理 |
|------|------|
| Reviewer 报 bug，Implementer 认可并修复，Review 复检通过 | 自动结束 |
| Implementer 认为误报并给出证据 | Reviewer 重新验证；成立则撤销，不成立进入下一轮 |
| 双方对行为或设计意图有分歧 / 两轮未解决 / Reviewer 失败 | 人工仲裁，不允许自动通过 |
| 自动修复 | 最多 2–3 轮，只对 `validated` 的 P0/P1 触发 |

回传通道按 Agent 选：Claude Code 用 Stop Hook `additionalContext` 或会话 inbox socket；Codex 用 `codex queue --thread`；OpenCode 用 `POST /api/session/{id}/prompt`。所有通道外面包一层 Session Adapter，负责会话 ID 绑定、忙碌排队、退出恢复、去重。注入给 Implementer 的消息要写清：快照 SHA、Findings、要求先核实再修、修完跑测试、报告哪些修了哪些拒了、不要改无关代码。

### 3.7 GitLab 落地要点

- 触发：`rules: - if: '$CI_PIPELINE_SOURCE == "merge_request_event"'`，push 新 commit 自动重跑。
- 范围：`--base "$CI_MERGE_REQUEST_DIFF_BASE_SHA" --head "$CI_COMMIT_SHA"`。
- 产出：`review.json` / `review.md` 作为 Job Artifact（保留 14 天）；第二阶段用 GitLab Discussions API 发行内评论，或输出 Code Quality 报告格式。
- Gate：先只让经过 Validator 确认的 P0 失败；P1/P2 只报告。不要一开始给机器人写权限。
- 可靠性：单个 Reviewer 超时或失败不能静默 PASS，结果标 `INCOMPLETE`；Reviewer 并发 2、单次超时 10 分钟、最多重试 1 次、diff 超 5000 行分批。

### 3.8 实施分期

| 阶段 | 内容 | 验收 |
|------|------|------|
| Phase 1（MVP） | `ai-review mr --base --head` + 一个 Reviewer Adapter + Finding JSON + GitLab CI Job + Artifact；复用 `mr-review` 规则 | 在一个测试仓库建 MR 自动出 `review.md/json`，P0 使 Job 失败 |
| Phase 2 | `ai-review local` 手动命令；第二个模型家族 Reviewer；Hook 自动触发（防抖、diff hash 去重、队列 + 后台 worker） | 本地改完自动入队出结果，不拖住会话；同一 diff 不重复审 |
| Phase 3 | Findings 自动回传原会话（Session Adapter）+ 有限修复循环 + 人工仲裁通知 + 历史 Finding 状态 | 一轮 Review→Fix→Re-review 跑通；冲突时正确暂停并通知人 |

### 3.9 开放问题

- [ ] 实际主用的 Implementer 是哪个（本机只确认装了 OpenCode）？决定 Phase 2 适配优先级。
- [ ] 私有 GitLab Runner 能否访问模型 API、用谁的额度/密钥，成本上限多少？
- [ ] P0 是否直接让 MR Pipeline 失败（现有 `mr-review` 只有 P0 阻断合并）？
- [ ] Reviewer 的两个模型家族怎么选（Claude + GPT？加 Gemini？）
- [ ] `REVIEW.md` 放每个仓库还是做成组织级模板？
- [ ] 是否允许 Phase 1 只用单 Reviewer 先跑通（R2「跨模型」先满足「与 Implementer 不同家族」）？

---

## 参考

- 原始对话素材：`data/chatgpt-ai-code-review.txt`、`data/chatgpt-ai-code-review-2.txt`
- 现有审查规则：`~/.claude/agents/mr-review.md`
- Claude Code Hooks：[code.claude.com/docs/en/hooks](https://code.claude.com/docs/en/hooks)；跨会话消息：[code.claude.com/docs/en/cross-session-messaging](https://code.claude.com/docs/en/cross-session-messaging)；CLI 参考：[code.claude.com/docs/en/cli-reference](https://code.claude.com/docs/en/cli-reference)
- Codex Hooks：[developers.openai.com/codex/hooks](https://developers.openai.com/codex/hooks)；CLI 参考：[developers.openai.com/codex/cli/reference](https://developers.openai.com/codex/cli/reference)
- OpenCode Server API：[opencode.ai/docs/server](https://opencode.ai/docs/server)；Plugins：[opencode.ai/docs/plugins](https://opencode.ai/docs/plugins)、[opencode.ai/docs/build/plugins](https://opencode.ai/docs/build/plugins)
- Gemini CLI Hooks：[geminicli.com/docs/hooks](https://geminicli.com/docs/hooks)
- GitLab MR 预定义变量：[docs.gitlab.com/ci/variables/predefined_variables](https://docs.gitlab.com/ci/variables/predefined_variables/)；Code Quality：[docs.gitlab.com/ci/testing/code_quality](https://docs.gitlab.com/ci/testing/code_quality/)
- 工具仓库：[integry/propr](https://github.com/integry/propr)、[openqodex/openqodex](https://github.com/openqodex/openqodex)、[cozuya/crbuddy](https://github.com/cozuya/crbuddy)、[The-PR-Agent/pr-agent](https://github.com/The-PR-Agent/pr-agent)
