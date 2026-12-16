# 需求文档：AI Coding 自动 Code Review 闭环

> **TL;DR**：希望 Implementer 完成修改后，自动用另一个模型家族的独立 Reviewer 审查，Findings 自动回到 Implementer 修复，冲突交人工仲裁。调研确认：本地触发（Stop Hook / 会话消息接口）技术上可行但需要多套 Agent 适配且会拖慢本地会话；现成工具（ProPR、OpenQodex）都不支持私有 GitLab 或完整闭环。**第一期以 GitLab MR Pipeline 为自动触发点**，复用现有 `mr-review` 规则，产出结构化 Findings 与 MR 产物；本地 Hook 触发在第二期，Findings 自动回传与修复循环在第三期。现有本机 `mr-review-watch` LaunchAgent 已能对新 push 自动审查并按行发讨论，第一期要先定与它的关系。

素材来源：两份 ChatGPT 分享对话经 `vibe-fetch` 抓取、清洗后存为 `data/chatgpt-ai-code-review.txt` 与 `data/chatgpt-ai-code-review-2.txt`（第二份是同一会话的续段，开头重复第一份末尾）。原文中的工具能力、API、版本等陈述已按官方文档和仓库逐条核查，出入见「调研」末节。

---

## 一、问题背景

### 1.1 现状

- 日常用 AI coding：Implementer 在一个会话里改代码、跑测试，结束后由人决定是否提交 MR。
- 已有跨模型审查 agent：`~/.claude/agents/mr-review.md` 定义了不同模型家族（`anexto-responses/gpt-5.4`）的 `mr-review` agent。它只读 `git diff <base>...HEAD`，输出 P0/P1/P2；diff 超过 800 行或 40 个文件时先输出 size warning。
- 已有本机自动 watcher：两个 LaunchAgent（`com.cf.mr-review-watch`、`com.cf.mr-review-watch.tts-gateway`）每 60 秒轮询 `feng.chen1` 的 open MR（voice-eval 8183、tts-gateway 8213），发现新 head 先发一条 pending 讨论，审完把每条发现按 diff 行发成行内讨论；P0/P1 线程保持 unresolved，P2 自动 resolve；新一轮审查完成后按“行是否变动 / 问题是否重复”处理旧线程。状态在 `~/.claude/state/mr-review-watch-<repo>/`。**合并门槛实际是**：CI 通过、`mr-health` 无红旗、且 AI review 的未决讨论全部 resolve（两个项目已开启 `only_allow_merge_if_all_discussions_are_resolved`，`only_allow_merge_if_pipeline_succeeds` 目前为 false）。P1 和 P0 一样会卡合并。
- 痛点：watcher 只在本机、只覆盖两个仓库、只审 `feng.chen1` 自己的 MR；Findings 靠人复制回 Implementer 会话；Implementer 与 Reviewer 的往返没有轮次上限，也没有冲突升级机制；审查失败只挂一条 unresolved 讨论，无人通知。
- 循环 review 的实证：voice-eval MR !343 在一天内经历 14 个 head、14 轮审查、24 条 P1 行内讨论（全部是 P1，无 P0/P2；另有 1 条未能挂到 diff 行留在 summary），集中在 `split_word` 折叠和 asked-name 两条启发式规则上；作者三次回复“accepted trade-off”，Reviewer 仍在后续 head 报出同一规则的新边界反例，直到 MR 合并才停止。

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
- 不改变现有合并门槛：CI 通过 + `mr-health` 无红旗 + AI Review 的 P0/P1 讨论已 resolve；AI Review 结论不是批准（GitLab CE 没有强制审批规则）。
- 不替代 whitebox 安全扫描，也不为其缺记录而阻塞流程。
- 第一期不做 Web UI、数据库和任务编排平台。

### 1.4 约束与现状条件

- 代码托管以私有化 GitLab 为主（本机 `glab` 已登录 `repo.advai.net`）；GitHub 为辅。
- 本机已安装 `opencode` v2.5.1、`glab`、`gh`；`codex`、`claude`、`gemini` 不在 PATH 上，需要时单独安装并登录。
- **Phase 1 硬前置**：CI Runner 必须能访问模型 API。当前模型调用走本机 magpie 代理（`~/.claude/settings.json` 的 `ANTHROPIC_BASE_URL=http://127.0.0.1:3425`），`mr-review` 调用 VSCode 扩展自带的 `claude` 二进制；共享/远程 Runner 访问不到 `127.0.0.1:3425`，也没有对应凭据。没有可达端点时 Phase 1 的 CI Job 跑不起来，要么先打通网络与专用凭据，要么改由现有 watcher 触发。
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

既然可以接受 MR 发起后的自动审查，**第一期用 MR 触发**。现有本机 `mr-review-watch` 已通过 LaunchAgent 轮询 MR 并自行审查、发行内讨论（见 1.1），它与 CI Job 是两种候选承载方式：若 Runner 到模型 API 可达，Phase 1 用 GitLab MR Pipeline 出结构化产物；若短期不可达，Phase 1 可先由本机 watcher 承载（替换其调用 `mr-review` 的一步），CI 只消费产物。二者并存时必须给讨论加同一 `### AI review (mr-review)` 标记并共用去重/门禁规则，否则同一 head 会发两套线程。把 Review Engine 做成与触发点无关的 CLI；本地 `ai-review local` 作为手动入口，Hook 自动触发在第二期接入。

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
  └─ 6. Gate：validated P0 使 Job 失败；P1/P2 记录
        │
        ├─ Artifacts: review.json / review.md / 各 Reviewer 原始输出
        └─ GitLab Discussions API 发行内评论（Phase 1 可选；格式与现有 watcher 一致）
        ▼
MR 页面：CI 状态 + 产物 + 人工判断（Review 不是 Approval）
```

### 3.3 Finding 数据模型

直接沿用现有 `mr-review` 的 P0/P1/P2 语义，保持已有 prompt 和习惯可用：

| 严重度 | 含义 | Gate |
|--------|------|------|
| P0 | 真实输入下出现错误结果、数据损坏或崩溃 | `validated` 的使 MR Pipeline 失败；同时作为未决讨论阻断合并 |
| P1 | 特定条件下失败，或明显增加维护成本 | 记录，不使 Pipeline 失败；未决讨论阻断合并（与现有 watcher 一致） |
| P2 | 可选建议 | 仅报告，自动 resolve |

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
      "file": "py/src/voice_eval/production/importer.py",
      "line": 355,
      "end_line": 357,
      "title": "Unused slice quota is not carried to later slices",
      "trigger": "7-day spread import, wanted=7, one day with no importable calls -> 6 calls imported",
      "evidence": "…",
      "suggested_fix": "…",
      "verification": "validated"
    }
  ]
}
```

`verification` 取值：`unverified` / `validated` / `rejected`。**只有 `validated` 的 P0 才触发 Gate 失败**，避免 Reviewer 幻觉卡住所有人。Phase 1 只有一个 Reviewer，没有第二个模型做逻辑复核，因此 `validated` 的含义限定为确定性校验通过：Schema 完整、文件与行号存在于本 diff、证据引用的代码片段在 head 中可见；不表示问题已被第二个模型确认。逻辑复核与 `rejected` 的复核放在 Phase 2 的双 Reviewer。

### 3.4 Reviewer 与隔离

- 至少两个不同模型家族；第一期可以一个 Reviewer 先跑通，配置里留列表，后续加第二个。目标形态：Reviewer A 查正确性/并发/生命周期，Reviewer B 查架构/接口/测试/安全，用不同 prompt。
- 每个 Reviewer 在独立只读临时目录（`git worktree add --detach` 或 CI 的只读 checkout）上运行，只看 base/head diff 与仓库上下文，不读 Implementer 对话历史，不共享 Reviewer 间结果。
- Reviewer 禁止写工作区、禁止拿部署/生产凭据；CI 用 Protected Variables，Fork/非保护分支不曝光密钥。
- 问题发现交给 Reviewer，修复交给 Implementer，不混职责。

### 3.5 规则来源

默认规则来自现有 `~/.claude/agents/mr-review.md` 的提示词（通用正确性、类型、测试质量、数据迁移、资源与失败路径；测试：断言锁可观察行为、不许删断言或加 skip）。仓库根目录的 `REVIEW.md` 放项目级专项规则，覆盖默认规则，规则不写死在代码里。语言专项（如 C++/Linux 的 UB、生命周期、data race、fd/EINTR、锁顺序）写在对应仓库的 `REVIEW.md` 里，不做成全局默认；当前主仓库（voice-eval、tts-gateway）是 Python 项目。

### 3.6 反馈与人工仲裁（第三期）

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

### 3.7 防止循环 Review

#### 实证：MR !343

| 指标 | 数值 |
|------|------|
| head 数 / 审查轮数 | 14 / 14（0fd632e3 → a717567d） |
| P0 / P1 / P2 | 0 / 25 / 0（24 条挂到 diff 行；1 条未能定位，留在 summary） |
| 同一规则反复出现 | 14 轮中涉及 split-word 折叠 11 轮、asked-name 判定 9 轮（部分轮次两者都有） |
| 作者明确接受 trade-off | 3 次（讨论 `f6d43dff`、`0c2353be`、`18db8e18`/`869ec807`） |
| 循环终止方式 | MR 合并（非机制终止） |

#### 成因

1. **无轮次上限。** watcher 每见一个新 head 就重新审查，每轮修复又暴露同一模糊规则的新边界，Reviewer 把新反例当新的未决 P1，循环没有出口。
2. **Reviewer 每次上下文都是全新的。** R2 隔离要求 Reviewer 不读 Implementer 对话，但当前实现也没有把此前 review 线程和作者回复作为输入；Reviewer 不知道自己报过同一规则，也不知道作者已接受为 trade-off。
3. **模糊规则缺少成文 oracle。** `split_word` 折叠、asked-name 判定这类启发式规则，没有一张明确的输入→期望输出表；Reviewer 只能按自己推断的意图判断，每一轮都发现“合法”的新反例。
4. **Implementer 按条修复，修一条暴露另一条。** 每一轮都在收紧边界，同时产生新的反例，形成拉锯。

#### 对需求与实现的要求

- **轮次上限与人工升级（R5/R6）。** 同一 MR 连续 N=3 轮（每轮出现 P0/P1）后，下一个 head 不再自动复审，改发一条未决的 `Kind: escalation` 讨论说明“Auto-review stopped after N review rounds with P0/P1 findings. A human decision is required.”；该讨论未 resolve 前 watcher 跳过此 MR。干净轮（无 P0/P1）或人工 resolve 后重新计数。现有 `mr-review-watch` 已按此实现（`MAX_REVIEW_ROUNDS=3`）。
- **历史上下文进入 Reviewer。** 后续审查必须把此前轮次的 finding（含未能挂到 diff 行的）和作者的人工回复作为上下文传给 Reviewer；自动生成的回复（reconcile 通知、系统 note）应过滤掉。Reviewer prompt 要求：作者明确接受的 trade-off 不再作为新 finding 报告，只报独立的新缺陷。现有实现用 `mr-review -c <history>` 传递，每次最多 20KB。
- **启发式规则要有成文 oracle。** 凡 diff 引入阈值、匹配、分类、计分等判定规则，仓库需提供已知答案表（或表驱动测试）写明输入与期望输出；表内不符按 P0/P1，表外边界取舍不算 bug。`REVIEW.md` 可列出 oracle 文件或测试路径。
- **Finding 要引用被违反的约定。** 没有成文依据（测试、文档、既有可观察行为、`REVIEW.md`）的意图分歧，归入人工仲裁，不自动判为 P1 阻断合并。

### 3.8 GitLab 落地要点

- 触发：`rules: - if: '$CI_PIPELINE_SOURCE == "merge_request_event"'`，push 新 commit 自动重跑。
- 范围：`--base "$CI_MERGE_REQUEST_DIFF_BASE_SHA" --head "$CI_COMMIT_SHA"`。
- 产出：`review.json` / `review.md` 作为 Job Artifact（保留 14 天）；行内评论用 GitLab Discussions API，格式与现有 watcher 一致（`### AI review (mr-review)` 标题、`Head:`/`Kind:`/`Severity:`/`Anchor:` 元数据，P0/P1 不 resolve，P2 自动 resolve），或输出 Code Quality 报告格式。
- Gate：先只让经过 Validator 确认的 P0 失败；P1/P2 只让 Job 记录，但 P1 的未决讨论仍阻断合并。不要一开始给机器人写权限。
- 可靠性：单个 Reviewer 超时或失败不能静默 PASS，结果标 `INCOMPLETE`，且 Job 必须非零退出或发一条 unresolved 讨论；不允许成功退出。Reviewer 并发 2、单次超时 20 分钟（与现有 watcher 的 `REVIEW_TIMEOUT=1200` 对齐；实测大 diff 单次审查耗时可达 16 分 53 秒）、最多重试 1 次、diff 超 5000 行分批；小 diff 可设更短超时。

### 3.9 实施分期

| 阶段 | 内容 | 验收 |
|------|------|------|
| Phase 1（MVP） | 先确认 Runner 可达模型端点；`ai-review mr --base --head` + 一个 Reviewer Adapter + Finding JSON + GitLab CI Job + Artifact；复用 `mr-review` 规则；明确与现有 watcher 的替代或并存关系 | 在一个测试仓库建 MR 自动出 `review.md/json`，`validated` P0 使 Job 失败，`INCOMPLETE` 非零退出 |
| Phase 2 | `ai-review local` 手动命令；第二个模型家族 Reviewer；Hook 自动触发（防抖、diff hash 去重、队列 + 后台 worker） | 本地改完自动入队出结果，不拖住会话；同一 diff 不重复审 |
| Phase 3 | Findings 自动回传原会话（Session Adapter）+ 有限修复循环 + 人工仲裁通知 + 历史 Finding 状态 | 一轮 Review→Fix→Re-review 跑通；冲突时正确暂停并通知人 |

### 3.10 开放问题

- [ ] 实际主用的 Implementer 是哪个（本机只确认装了 OpenCode；当前 Implementer 会话是 Claude Code，`claude` 二进制来自 VSCode 扩展）？决定 Phase 2 适配优先级。
- [ ] **Phase 1 硬前置**：私有 GitLab Runner 如何访问模型 API（当前走本机 `127.0.0.1:3425` magpie 代理，Runner 不可达），用谁的额度/密钥，成本上限多少？
- [ ] Phase 1 的 CI Job 与现有本机 `mr-review-watch` 是并存、替代，还是 Runner 不可达时先用 watcher 承载？
- [ ] P0 是否直接让 MR Pipeline 失败（现有 `mr-review` CLI 只在输出含 P0 时退出 1，实际合并门槛是 P0/P1 未决讨论加项目讨论门禁）？
- [ ] Phase 1 的 `validated` 是否接受为“确定性校验（schema + 行号在 diff 内）”，逻辑复核留到 Phase 2 双 Reviewer？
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
