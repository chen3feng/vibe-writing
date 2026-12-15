# 写给非英语母语者的技术英语：从四份风格指南到 Vale 自动检查

> 技术英语不是"英语好"的代名词。它是一套可执行的约束：祈使句、主动语态、短句、一词一义。这篇文章梳理 Google、Microsoft、Proxmox 与 ASD-STE100 四套规范的交集与冲突，并给出一套可以落地的 Vale 检查方案。

## 引言：写英文文档最容易犯的错，是把它当成英语作文

国内工程师写英文技术文档，最常见的做法是先写中文，再"翻译"成英文。中文里习惯的无主句、长定语、客套话，会原样搬进英文。读起来语法大致正确，但语义密度很低：读者需要反复回读才能确定谁做了什么、条件是什么、下一步该点哪里。

更麻烦的是，这类问题靠人工 review 很难稳定发现。review 的人习惯了同样的写法，或者忙于看技术内容，不会逐句挑 "please"、"utilize" 和被动语态。

解决办法不是多背单词，而是两件事：

1. **选一套成熟的风格指南作为约束**，把主观的"写得好不好"变成客观的"是否符合规则"。
2. **把规则写成自动检查**，用工具在编辑器里实时提示，而不是靠人脑记几百页手册。

这篇文章的资料来自一次 Google AI 模式的对话，主题正是"技术英语规范与落地"。对话里先后比较了 Proxmox、Google、Microsoft、ASD-STE100 四套体系，最后落到 Vale 配置。原文实录见 `data/google-aimode-technical-english.txt`。下面对其中的事实做了独立核查，并剔除了对话里未经证实或明显不准确的表述。

---

## 一、四套指南，分别是谁

技术写作领域并没有唯一标准。实际被广泛引用的，是下面四套。

### Google Developer Documentation Style Guide

Google 面向开发者的文档规范，免费公开在 [developers.google.com/style](https://developers.google.com/style)。它的定位是 API、SDK、云服务和命令行工具文档。核心主张可以在官方的 [Highlights](https://developers.google.com/style/highlights) 页直接读到：

- 用**第二人称** "you"，不用 "we"。
- 用**主动语态**，明确动作的执行者。
- **条件放在指令前面**，不要放在后面。
- 用**句子首字母大写**（sentence case）写标题。
- 用**序列逗号**（serial comma，即 Oxford comma）。
- 代码相关内容用 code font，**界面元素用粗体**。
- 为图片提供 alt text。

Google 的风格偏极客、克制，对代码格式、命令行示例、占位符的规则尤其细。

### Microsoft Writing Style Guide

微软的写作规范，入口在 [learn.microsoft.com/style-guide](https://learn.microsoft.com/en-us/style-guide/welcome/)。它覆盖 Windows、Office、Azure 等产品面向的用户文档，特点是有一个非常庞大的 **A–Z word list**，逐个词规定该用哪个、不该用哪个。

和 Google 最大的差别在调性：Microsoft 鼓励**温暖、自然、像对话**的语气，允许使用缩略形式（contractions，如 don't、you're），在面向普通用户的界面文案里更重视亲切感；Google 则更强调客观和简洁。

### Proxmox Style Guide

开源虚拟化项目 Proxmox 的官方规范，包含技术写作规范、代码规范和品牌视觉规范。它的技术写作规范见 [Proxmox Technical Writing Style Guide](https://pve.proxmox.com/wiki/Technical_Writing_Style_Guide)。

Proxmox 的规则比前两家更严苛，也更有意思：

- 操作步骤用**第二人称祈使句**，不必加 should、could 这类情态动词；描述特性用第三人称陈述句。
- **禁止第一人称单数**（I、me），尽量避免第一人称复数（we）；只有在句子否则会过于复杂时，才允许 `we recommend`。
- 主动语态，平均句长控制在 **15–20 个词**。
- **缩写词首次出现要拼出全称**，括号注明缩写；如果全文只用一次，就不要用缩写。
- **不能单独用 "Proxmox" 指代某款产品**，必须写全称 Proxmox VE、Proxmox Backup Server 或 Proxmox Mail Gateway。
- 一级、二级标题用 Title Case，其余层级用 sentence case。
- 常见缩略形式（it's、you're、that's）可用，但禁止名词 + 动词缩略（如 "Proxmox's the leading…"）。

Proxmox 的文档质量在开源界口碑很好，很大程度上来自这套规范，以及它在邮件列表补丁审核中的严格执行。

### ASD-STE100（Simplified Technical English）

这是四套里最特殊的一套。ASD-STE100 是 **ASD（Aerospace, Security and Defence Industries Association of Europe）** 发布的受控自然语言标准，最早由欧洲航空工业协会在 1970 年代末制定，1986 年发布 AECMA Simplified English Guide，2005 年成为国际规范，2025 年成为国际标准。官方信息见 [asd-ste100.org](https://www.asd-ste100.org/)。当前版本是 **Issue 9，2025 年 1 月 15 日**。

它的出发点是航空航天维修手册：读者可能只懂基础英语，看错一句操作步骤可能造成安全事故。所以它不是"风格建议"，而是一套硬约束：

- 约 900 个批准词的核心词表，一词一义、一词一性（词典另有约 1200 个不批准词及替代表达）。
- 严格限制句长（操作步骤每句最多 20 个词，描述性文本和注释最多 25 个词）和多词名词长度（最多 3 个词）。
- 禁止缩略形式（contractions），限制 -ing 形式只作技术名词或技术名词内的修饰语，禁止同义词替换。
- 不规定缩写词（abbreviations）规则，由各行业或公司自行约定。

---

## 二、四套规则的共识与冲突

四套指南在大的方向上一致：清晰、主动、短句、一致术语。但在具体执行上，尤其是"面向非英语母语者"这个场景下，它们有明显的冲突。

### 共识：可以直接照搬的部分

| 规则 | Google | Microsoft | Proxmox | STE |
|---|---|---|---|---|
| 主动语态 | 是 | 是 | 是 | 是 |
| 第二人称 / 祈使句 | 是 | 是 | 是 | 是 |
| 短句 | 是 | 是 | 15–20 词 | 严格上限 |
| 术语一致 | 是 | 是 | 是 | 强制一词一义 |
| 避免客套词 please | 词表限制 | 词表限制 | 未单列 | 词表未收录 |

### 冲突一：缩略形式（contractions）

Google 和 Microsoft 都**鼓励**用 don't、it's 这类缩略形式，认为语气更自然、更像对话；Google 甚至专门推荐否定缩略形式（isn't、don't、can't），理由是扫读时 "not" 反而容易被漏看。Proxmox 允许常见缩略形式，但禁止名词 + 动词缩略。STE 则**严格禁止**，必须写 do not、it is，理由是不易理解（Rule 4.2）。

对非英语母语团队来说，这条冲突的结论很明确：**跟 STE 走，禁用否定缩略形式**。自然感可以牺牲，歧义不能引入。

### 冲突二：动名词（-ing）和名词堆砌

这一点常被简化成"Google/Microsoft 鼓励 -ing，STE 禁止"，实际没那么对立：

- Google 的标题规范明确建议避免用 -ing 动词开头，推荐 `Transfer data sets` 而不是 `Transferring data sets`，理由是 -ing 作首词时跨语言翻译不一致。
- Microsoft 的意见是"谨慎使用"：`Meeting requirements` 既可能指"会议的需求"，也可能指"满足需求"，写标题时要消除歧义。
- STE 的规则最硬（Rule 3.5）：-ing 形式只允许作技术名词（如 Cleaning、Testing、Troubleshooting）或技术名词里的修饰语（如 degreasing agent），其余用法改写。

真正拉开差距的是名词堆砌：STE Rule 2.1 规定多词名词不超过 3 个词，超过就写全称或用 of / for 拆开；Google 和 Microsoft 没有这条硬上限。对非母语读者，限制多词名词长度恰恰是最友好的一条约束。

### 冲突三：词汇的"高级"与"简单"

Google 和 Microsoft 的词表推荐 ensure、verify 这类动词；STE 词典把 ensure、verify、check 都映射到 make sure，把 choose 映射到 select，把 initiate 映射到 start，把 terminate 映射到 stop。后者对非母语读者更友好，但前者更接近母语技术写作的自然习惯。

这一条不需要一刀切。更实用的做法是**统一核心动词**，确保同一个动作在全篇用同一个词，而不是纠结某个动词是否足够"高级"。

---

## 三、给非英语母语团队的折中方案：Global English

如果把完整的 ASD-STE100 直接压给一个非母语研发团队，结果通常是没人写得动文档。900 词的词表加上词性限制，学习成本太高。

更现实的方案是 **Global English**：以 Google / Microsoft 的结构为骨架，叠加 STE 的"防误读补丁"。具体只需要定死四条底线，再用工具兜底：

### 1. 禁用否定缩略形式

don't → do not，can't → cannot，isn't → is not。这条规则成本最低，收益最直接。

### 2. 核心动词一词一义

团队内部约定高频动词的唯一写法：

| 动作 | 统一用 | 不用 |
|---|---|---|
| 启动 | start | launch, initiate, boot up |
| 停止 | stop | terminate, halt, kill, abort |
| 选择 | select | click, choose, pick |
| 确保 | verify | check, confirm, validate, ensure |

### 3. 强制祈使句 + 主动语态 + 短句上限

操作步骤以动词原形开头。操作步骤每句不超过 20 个词，原理说明不超过 25 个词。这个规则对非母语作者特别友好：拆成短句后，时态和主谓一致的出错率会大幅下降。

### 4. 限制名词连用

复合名词不超过 3 个词。超过就用 of / for 拆开：

- 不通：`cluster node network configuration file`
- 可以：`network configuration file for the cluster node`

### 5. 工具兜底

四条规则写进规范手册还不够，要写进 Vale 的规则里。下一节给出完整配置。

---

## 四、用 Vale 把规则变成检查

[Vale](https://vale.sh/) 是一个开源的命令行文档检查工具（linter），可以把风格指南写成 YAML 规则，在本地、编辑器和 CI 中检查 Markdown、AsciiDoc、reStructuredText 等格式。

官方文档在 [vale.sh/docs](https://vale.sh/docs)。它的核心概念是：

- **StylesPath**：规则文件存放目录。
- **Packages**：可以从 Vale 的包仓库下载第三方风格包。
- **BasedOnStyles**：在 `.vale.ini` 里按文件类型启用哪些风格。
- **规则开关**：`Style.RuleName = NO` 可以关闭某条规则。

Vale 的包库（[github.com/vale-cli/packages](https://github.com/vale-cli/packages)）里维护了 Google 和 Microsoft 规则包（分别发布在 [github.com/vale-cli/Google](https://github.com/vale-cli/Google) 和 [github.com/vale-cli/Microsoft](https://github.com/vale-cli/Microsoft)；原 `errata-ai` 组织已更名为 `vale-cli`）。注意：包名随上游变化，配置前先在 Vale 文档和包库确认当前名称。

### 基础配置

在仓库根目录创建 `.vale.ini`：

```ini
StylesPath = .vale/styles
MinAlertLevel = suggestion
Packages = Google, Microsoft

[*.md]
BasedOnStyles = Vale, Google, Microsoft, STE-Lite

# 关闭 Google / Microsoft 鼓励缩略形式的规则，避免与 STE 冲突
Google.Contractions = NO
Microsoft.Contractions = NO
```

运行 `vale sync` 下载规则包，然后用 `vale docs/` 或 `vale README.md` 检查。

### 自定义 STE-Lite 规则

在 `.vale/styles/STE-Lite/` 下放四个规则文件。

**1. 禁止否定缩略形式**：`NoNegativeContractions.yml`

```yaml
extends: substitution
message: "请使用完整形式 '%s' 替代 '%s'。"
level: error
ignorecase: true
swap:
  don't: do not
  doesn't: does not
  didn't: did not
  can't: cannot
  couldn't: could not
  won't: will not
  wouldn't: would not
  shouldn't: should not
  isn't: is not
  aren't: are not
  wasn't: was not
  weren't: were not
  haven't: have not
  hasn't: has not
```

**2. 限制句子长度**：`SentenceLength.yml`

```yaml
extends: occurrence
message: "单句超过 22 个词，请拆分。"
level: warning
scope: sentence
max: 22
token: \b\w+\b
```

**3. 统一核心动词**：`OneWordOneMeaning.yml`

```yaml
extends: substitution
message: "请使用团队统一动词 '%s' 替代 '%s'。"
level: warning
ignorecase: true
swap:
  launch: start
  initiate: start
  "boot up": start
  terminate: stop
  halt: stop
  kill: stop
  abort: stop
  choose: select
  pick: select
  check: verify
  confirm: verify
  validate: verify
  ensure: verify
  exhibit: display
  showcase: display
```

**4. 限制名词堆砌**：`NounClusters.yml`

```yaml
extends: sequence
message: "连续名词超过 3 个词，请用介词拆开。"
level: suggestion
tokens:
  - tag: NN|NNS|NNP|NNPS
  - tag: NN|NNS|NNP|NNPS
  - tag: NN|NNS|NNP|NNPS
  - tag: NN|NNS|NNP|NNPS
```

### 接入编辑器与 CI

- **VS Code**：安装 [Vale VSCode](https://marketplace.visualstudio.com/items?itemName=chrischinchilla.vale-vscode) 插件（作者 Chris Chinchilla）。打开含 `.vale.ini` 的仓库根目录，违规处会出现波浪线。
- **GitHub Actions**：用 `vale-cli/vale-action@v2`，在 PR 上自动运行（该 action 会自己执行 `vale sync`）。把 `fail_on_error` 设为 `true`，error 级别的规则会让检查失败；warning 和 suggestion 只报告、不阻断。

一个最小工作流：

```yaml
name: Lint Docs with Vale
on: [push, pull_request]

jobs:
  vale:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: vale-cli/vale-action@v2
        with:
          files: docs/
          fail_on_error: true
```

---

## 五、中文技术文档中译英的专项避坑

中文和英文的句法差异，是中译英技术文档最容易翻车的地方。三类问题最典型：

### 1. 无主句

中文省略主语是常态，英文除祈使句外必须有主语。

| 中文 | 中式直译 | 地道改写 |
|---|---|---|
| 填写参数后，点击“应用”按钮即可生效。 | After filling in the parameters, clicking the "Apply" button will take effect. | After you enter the parameters, select **Apply**. The changes take effect immediately. |
| 支持通过 API 批量创建虚拟机。 | Supports batch creation of VMs via API. | Proxmox VE lets you create VMs in batches through the API. |

### 2. 前置长定语

中文把修饰语堆在名词前面，英文遵循尾重原则（end-weight），长修饰语应后置或用从句拆开。

| 中文 | 中式直译 | 地道改写 |
|---|---|---|
| 删除所有状态为“已过期”且未绑定活跃节点的备份策略。 | Delete all status-is-expired and not-bound-to-any-active-node backup policies. | Delete all backup policies that have an **Expired** status and are not bound to any active nodes. |

### 3. 中文标点

| 中文习惯 | 英文规范 |
|---|---|
| 顿号 `、` | 逗号 + 序列逗号：`CPU, memory, and disk` |
| 界面元素加引号：点击“确定” | 界面元素加粗、去引号：Select **OK** |
| 书名号《管理员手册》 | 斜体或直接链接：See the *Proxmox VE Administration Guide* |
| 全角冒号、括号、空格 | 半角符号；数字与单位间加空格：`16 GB` |

---

## 六、总结

技术英语的核心不是词汇量，而是约束。四套指南给出了不同的约束强度：

- 面向开发者文档，用 **Google** 的规则做骨架。
- 面向终端用户界面，参考 **Microsoft** 的 A–Z 词表和语气。
- 开源项目内部，可以借鉴 **Proxmox** 的祈使句、禁第一人称和品牌全称规则。
- 面向非英语母语读者、容错要求高的场景，叠加 **ASD-STE100** 的防误读补丁：禁否定缩略、一词一义、短句上限、限制名词堆砌。

真正让规范活下来的，不是手册，而是 **Vale + CI**。规则写成 YAML，检查进 PR，违规在编辑器里实时标红。对非英语母语团队，这比发一本写作指南有效得多。
