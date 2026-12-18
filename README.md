# paper2zh — 英文论文 PDF → 中文 Markdown

把英文论文 PDF 变成中文 Markdown，**公式还是公式、图片还在原位、表格不散架**。

给 Windows 上不懂命令行的人用：把仓库链接复制给 AI ，之后只跟 AI 说话（WorkBuddy / 豆包工作 / Deepseek Harness / Codex / Claude Code 等都行）。

> **适用平台：Windows 10 / 11（x64）。** 本项目由 `.cmd` 启动器 + 嵌入式 Windows Python +
> MinerU 的 Windows 基础包（DirectML / Vulkan）组成，**不支持 macOS 和 Linux**。
> 其他平台可以直接用 [MinerU](https://github.com/opendatalab/MinerU) 本体解析，
> 但本项目的「让 AI 帮你装」「手动怎么装」这一层不适用。

## 让 AI 帮你装（不想碰命令行就选这个）

复制这一句，发给能执行本机命令的 AI（WorkBuddy、豆包工作、Deepseek Harness、Codex、Claude Code 等桌面客户端）：

> 安装 https://github.com/Hyp3rY/paper2zh

它会自己看仓库里的 [AI-INSTALL.md](AI-INSTALL.md)，去最新 Release 下载轻包、解压、
运行安装并自检，全程不用你动手。

> 纯聊天 AI 没有终端权限，无法使用。

## 怎么用

对 AI 说：

> /paper2zh 把 D:\论文\xxx.pdf 翻成中文

也可以先输入 /paper2zh ,再把 PDF 拖进 AI 窗口。

产物在 PDF 旁边的 `翻译结果\<文件名>\`：

```
中文版.md        中文版
中英对照.md      中英对照版
images\          图片
qa.json          自动检查结果
先读我.txt        这份文件的说明
```

给 agent / 终端用时统一走纯 ASCII 的 `paper2zh.cmd`；普通用户不需要命令，直接 `/paper2zh` 即可。

**选模型**：优先选响应快的通用模型，不必上最强推理模型——快模型约 1–3 秒/段，慢模型可能 5–15 秒/段。也可以用**在线模型调度本机 LM Studio**：先加载一个模型，工具检测到后会主动问你要不要用。

## 效果展示

一篇 4 页、双栏、带公式 / 图 / 表 / 页眉页脚的合成论文，内容全部虚构：

[示例 PDF](samples/demo-paper/demo-paper.pdf) ·
[在线版 中英对照.md](samples/demo-paper/翻译结果/demo-paper/中英对照.md) ·
[样本说明与复现步骤](samples/demo-paper/README.md)

![原 PDF / 在线版对比](samples/demo-paper/preview-comparison-online.webp)

![图与公式细节](samples/demo-paper/preview-detail.webp)

> 译文通过了公式、图片、表格、引用、句子完整、语言六项质检；77 段一次收齐。

### 复杂排版压力测试

另一篇 3 页合成论文，专门压测多子图、行级标签、符号表和数据表：

[示例 PDF](samples/complex-demo/complex-demo.pdf) ·
[中文版](samples/complex-demo/翻译结果/complex-demo/中文版.md) ·
[中英对照](samples/complex-demo/翻译结果/complex-demo/中英对照.md) ·
[样本说明](samples/complex-demo/README.md)

![原 PDF / 译文 Markdown 对比](samples/complex-demo/preview-comparison-pdf-md.webp)

## 项目背景

这个项目起源于一个具体问题：让 AI 直接读英文论文 PDF，它往往会现场写一堆
`pdfplumber` / `PyPDF2` / OCR 脚本，反复试错、烧掉大量 token，最后公式、图片、表格还容易坏。

作者想做的不是「另一个 PDF 翻译器」，而是把这件事拆成两半：

- **解析、回填、渲染、质检**交给确定性脚本（MinerU + 本项目）；
- **翻译**交给 AI，因为这是它真正擅长的事。

于是有了这个 skill：AI 拿到的不是「一个 PDF」，而是一份已经切好块、公式已经保护好的段落清单；
它只负责翻译和判断，最终 Markdown 由 MinerU 官方渲染器生成。这样公式、图片、表格能逐字节保真，
译文质量则取决于执行翻译的模型。

目标用户很明确：**Windows 上不懂命令行的同事**——把仓库链接丢给 AI 安装，之后只跟 AI 说话。
所以整个项目刻意没有 GUI、没有云服务、不装 torch、不要求管理员权限，也不要求用户会命令行。

## 下载

到 [Releases](https://github.com/Hyp3rY/paper2zh/releases/latest) 下载：

| 文件（文件名以实际 Release 为准） | 大小 | 用于 |
|---|---|---|
| `paper2zh-*-win-x64-lite.zip` | 约 13 MB | **推荐**。自带嵌入式 Python 和全部源码，首次使用联网下载依赖与模型 |
| `paper2zh-*-win-x64-full.zip` | 约 1.9 GB | 断网环境。体积大，可能只放在 Release 说明的网盘里 |

> 文件名里的 `*` 是版本号，**不用记**——到 [最新 Release](https://github.com/Hyp3rY/paper2zh/releases/latest)
> 看当前版本即可。下载轻包后，直接看下一节「怎么装」。

## 手动怎么装（两步）

1. 解压到一个找得到的位置（推荐纯英文路径，例如 `D:\Tools\paper2zh`）
2. 双击 **`1-开始安装.cmd`**：下载依赖（约 0.8 GB）与模型（约 2 GB），
   自动装进 AI 工具并自检；第一次约 5–10 分钟，断点续传

出问题再双击一次 `1-开始安装.cmd`，它会跳过已完成的部分、重新检查并修复。

## 支持的 agent

| 工具 | 读取位置 |
|---|---|
| DSH / Codex | `~\.agents\skills\paper2zh` |
| Claude Code | `~\.claude\skills\paper2zh` |
| WorkBuddy 国服 | `~\.workbuddy\skills\paper2zh` |
| WorkBuddy 国际服 | `~\.workbuddy-ai\skills\paper2zh` |
| 豆包 | `~\Doubao\skills\paper2zh` 与 `…\.doubao\agent_mode\workspace\.user_skills\paper2zh` |

安装脚本会先探测这些客户端在不在，装完再刷新；纯 UI 导入的客户端可以用同目录下生成的
`paper2zh-skill.zip` 手动导入。WorkBuddy / 豆包装完需要**重启客户端**才会在「技能」里出现。

skill 只用通用字段（`name` / `description` / `whenToUse`），不用任何厂商私有扩展。

## 建议配置与占用空间

| 项目 | 建议 |
|---|---|
| 系统 | Windows 10 / 11，64 位（**只支持 Windows**） |
| 内存 | 最低 8 GB，推荐 16 GB |
| 硬盘剩余 | 至少 6 GB（安装脚本会检查），推荐留 10 GB |
| 显卡 | 可选。有独显（≥ 6 GB 显存，支持 Vulkan / DirectML）会自动走 `standard` 档，快很多；没有就自动用 CPU 的 `basic` 档，慢 3–5 倍 |
| 网络 | 轻包首次安装要下载约 2.8 GB |
| 权限 | **不需要管理员权限**，不写注册表、不改 PATH |

**占用空间**

| 阶段 | 占用 |
|---|---|
| 轻包 zip | 12.6 MB |
| 轻包解压后 | 约 24 MB |
| 轻包装完（依赖 + 模型） | **约 2.8 GB**（实测 2.74 GB：依赖 760 MB + 模型 2,022 MB + Python 21 MB） |
| 完整包 zip | 1.94 GB |
| 完整包解压后 | 约 2.55 GB（依赖和模型都在里面，不再下载） |
| 每篇论文产物 | 约 5–10 MB（实测 9 MB 左右，图片多的论文更大） |
| 中文路径兼容副本 | 约 60 MB（`%LOCALAPPDATA%\paper2zh\libs`，只有安装路径含中文时才生成） |

> 安装过程中 pip 还会占用 0.5–1 GB 缓存（`%LOCALAPPDATA%\pip\Cache`），装完可以删，不影响使用。

## 翻译速度、成本与本地模型

paper2zh 只负责解析、切块、回填和质检；**真正翻译的是你选的那个 AI 模型**。
同一篇论文，换一个模型，总耗时可能差 3–5 倍，这跟工具本身无关。

| 环节 | 由什么决定 | 大致参考 |
|---|---|---|
| 解析 PDF | 本机硬件 | 有独显约 1–2 秒/页；纯 CPU 约 7 秒/页（15 页约 2 分钟） |
| **翻译** | **你选的 agent 模型** | 快模型 1–3 秒/段；推理型或慢模型 5–15 秒/段 |
| 回填、渲染、质检 | 脚本 + CPU | 几秒到十几秒 |

几条实用建议：

- **翻译优先选响应快的通用模型**，不必上最强的推理模型；
- 一次取 8–15 段（`next --limit`），太多会拉长单次输出，太少往返次数多；
- 先翻 2–3 页确认质量和术语，再整篇跑；
- 翻译阶段 `status` 会显示「已翻 x/y 段」，可随时看真实进度；
- 如果慢得异常，先排除 agent 平台排队 / 限流，再考虑换模型。

> 一句话：**解析速度看你的电脑，翻译速度看你选的模型。**

**省 token 的做法**：质检通过就停，只改 `qa.json` 指出的段落；不要做
「连字符空格、粘性/黏性、措辞更顺」这类润色——输出 token 比输入贵得多。

### 在线模型调度本机 LM Studio（可选，对配置要求略高）

本机装了 LM Studio 并加载了本地模型的话，Agent 会问是否使用本地模型，节省翻译时昂贵的 token 输出费用。

**首选 Hy-MT3-7B**：腾讯混元的翻译专精模型，Apache 2.0，7B 体量、量化后约 4–5 GB。
我们实测下来，它的中文自然度、术语保持和输出干净程度比 Qwen3.5-9B 更顺手，速度也更快；
`local` 会自动识别 Hy-MT3，使用官方翻译/术语任务模板，不再套用通用 system prompt。

```cmd
paper2zh.cmd prepare "论文.pdf" --local-model "hy-mt3-7b"
paper2zh.cmd local --workdir "<产物目录>" --limit 20
```

如果已经加载的是 Qwen 等其他本地模型，也可以继续用，只是提示词和采样参数走通用本地模式。

`local` 会逐段调用 LM Studio 的本地接口（关闭 thinking），单段上下文约 500 token，
8 GB 显存 / 8–16k 上下文也能跑；翻完照常 `finish`。

- **只使用 LM Studio 里已经加载的模型**，不会自动加载；多个模型同时加载时会要求你指定；
- `paper2zh.cmd local --probe` 可以看当前已加载的是哪个；
- 解析完如果检测到本地模型，工具会提示你选择；
- Hy-MT3 的官方任务示例已放在 `references/hy-mt3-task-examples.md`，不依赖 GitHub。

**成本参考（同一篇 18 页论文，实测）**

| 方式 | API 费用（18 页） | 用时（18 页） | 说明 |
|---|---|---|---|
| 当前 AI 模型（DeepSeek V4.1 Flash） | 约 **¥0.23（谷时）** / 约 **¥0.56（峰时）** | 约 3 分钟 | 全文交给在线模型 |
| 在线模型调度本机 LM Studio | 约 **¥0.06（谷时，实测）** | 约 7 分钟 | `local` 逐段调 LM Studio；在线模型只发命令、读结果 |
| 全本地 | ¥0（忽略电费） | — | 需要高质量本地模型及本地 Agent，要求配置更高，受上下文限制，未实测 |

> 价格为实测参考：DeepSeek V4.1 Flash 分时计价，峰谷差约 2–3 倍；其他模型不一定有分时价。
> 本地模式约为纯在线的 **1/4**，省的是在线模型输出 Token 费用，内容较长时更明显。
> 用时含解析、翻译与出稿；纯在线约 **3 分钟**，本地 + 在线调度约 **7 分钟**。
> 笔记本 RTX 2070 满载约 115 W，7 分钟电费约 **¥0.008**，可以忽略。
> 后台跑、批量跑才是本地模式划算的地方。


### 本地翻译质量（Hy-MT3-7B 优先）

实测 18 页论文，Hy-MT3-7B 的译文可读、公式和数字完整，中文比 Qwen3.5-9B 更自然，
术语保持和输出干净程度也更好；Qwen3.5-9B 仍可备用。

本地模型仍有三个常见短板：

- 术语偶尔会被临时换为同义或近义词；
- 作者名会被音译；
- 少量字面直译和语序问题。

新版 `finish` 会自动按 `glossary.csv` 统一术语、恢复作者原名、清理中文连字符；
语义问题仍需在线模型检查。**术语表先用当前在线模型确认**，本地模型只负责按表翻译。

> 这是实测体感，不是严格 benchmark：Hy-MT3 是翻译专精模型，Qwen 是通用模型；
> 格式、公式和术语最终仍由脚本校验，不能只靠模型的“听话程度”。

### 本地配置及模型参数（实测）

| 项 | 设定 |
|---|---|
| 首选模型 | Hy-MT3-7B（Apache 2.0，Q4 约 4–5 GB） |
| 备选模型 | Qwen3.5-9B Q4（约 6.5 GB 权重） |
| CPU | Intel(R) Core(TM) i9-9900KF CPU @ 3.60GHz |
| RAM | 32 GB DDR4 3200 |
| 显卡 | NVIDIA GeForce RTX 2070 Laptop |
| 上下文 | 4096（Hy-MT3-7B 官方建议 4096） |
| GPU Offload | 拉满 |
| Enable Thinking | **关**（否则只输出 reasoning） |
| Temperature | Hy-MT3：0.7；Qwen：0.2 |
| Top P | Hy-MT3：0.6；Qwen：0.2 |
| Top K | Hy-MT3：20 |
| Repetition Penalty | Hy-MT3：1.05 |
| Presence Penalty | Qwen：0.2 |
| Max Concurrent | 1 |
| 翻译速度 | Hy-MT3：约 45–55 tok/s；Qwen：约 40 tok/s |
| 已加载模型 | 只加载一个；`local` 只使用已加载的模型 |



## 技术要点

- **本地解析**：MinerU 4.2（`mineru>=4.2,<5`），不调用任何云解析服务
- **不装 torch**：Windows 基础包自带 ONNX（DirectML）+ llama.cpp（Vulkan），
  有卡机器直接吃显卡，无卡机器退回 CPU
- **只翻文字**：改写 middle_json 里 `type=="text"` 的条目，再由 MinerU 官方渲染器出 md；
  公式、图片、表格一个字节都不碰
- **质检是脚本判的**：公式数量与逐条 LaTeX、图片路径集合、表格结构、交叉引用、
  正文句子完整性、英文残留率，六项全过才算出稿

## 还能导出 Word / PDF

结束时 Agent 会问是否需要导出 Word / PDF，或手动：

```cmd
paper2zh.cmd finish --workdir "<产物目录>" --docx   :: 出稿时一起导 Word
paper2zh.cmd finish --workdir "<产物目录>" --pdf    :: 出稿时一起导 PDF
paper2zh.cmd export --workdir "<产物目录>"          :: 事后补导 Word（默认）
paper2zh.cmd export --workdir "<产物目录>" --pdf    :: 事后补导 PDF
```

Word 会生成 `中文版.docx` / `中英对照.docx`；PDF 会生成 `中文版.pdf` / `中英对照.pdf`。

- Word：公式是可编辑的 OMML、图片内嵌，多子图会按原排版并排；
- PDF：本地把 Markdown 转成带 MathML 的 HTML，再用 Windows 自带 Edge/Chrome 无头打印；
  不需要联网，图片会取当前产物目录里的 `images/`；找不到 Edge 时可用 `PAPER2ZH_BROWSER` 指定浏览器路径。

## 已知限制

- **扫描件也能解析**（本地 OCR），但清晰度决定识别质量；建议翻完先核对前两页，数字版 PDF 仍然最稳
- 无独显的机器慢 3–5 倍（约 7 秒/页）
- 参考文献、代码块不翻译，保留原文
- 多栏/复杂版式的阅读顺序取决于 MinerU 的解析结果
- 图片默认：多子图按原页面 bbox 合成响应式网格，宽屏并排、半屏尽量保持原列数、很窄才回落，整组最多 1400px，网格单图最多 640px；单图宽度随视口在 480–810px 之间；
  单图另限高约 42vh/420px，网格图约 38vh/380px，竖屏半屏阅读时不会一张图占整屏。
  半栏单图在单栏 Markdown 里最多 480px（半屏阅读不占满）；通栏图保持原比例。
  Word 同步处理：连续多图并排成表格，半栏单图放大到页宽。
  要纯 Markdown 语法可设 `PAPER2ZH_PLAIN_IMAGES=1`，关掉放大设 `PAPER2ZH_FIGURE_EXPAND=0`，
  关掉多子图排版设 `PAPER2ZH_FIGURE_GRID=0`
- 安装路径含中文时，程序会自动把推理库复制到 `%LOCALAPPDATA%\paper2zh\libs` 以兼容

> 早期版本叫 `pdf2zh`，因与 [PDFMathTranslate](https://github.com/PDFMathTranslate/PDFMathTranslate) 的同名工具冲突而更名；旧链接会 301 到新仓库。

## 许可

本项目代码采用 **MIT**。分发物里包含 MinerU 及其依赖，各自保留原许可证；
**MinerU 不是 MIT**，见 `THIRD_PARTY_NOTICES.md`。

## 免责与致谢

**非官方项目**，与 OpenDataLab 无关。感谢 [MinerU](https://github.com/opendatalab/MinerU)
提供解析能力——没有它这个项目不会存在。

