# paper2zh v1.3.1

v1.3.1 是一个以「复杂论文排版 + 本地 Hy-MT3」为主的维护版本。

这一版没有重做流程，重点是把真实论文里反复出现的结构问题修到脚本层：图注错位、表格分组表头、上下标、期刊信息、参考文献标题、脚注拼接和解析器类型混用。

## 一、Hy-MT3 本地适配

- `local` 检测到模型名包含 `hy-mt3` 时，改用官方默认翻译/术语模板：
  - 不发送自定义 system prompt；
  - user prompt 使用官方 `将以下文本翻译为简体中文…` 结构；
  - 术语使用官方 `参考下面的翻译：` 格式。
- 按官方 7B 推荐参数发送：
  - `temperature=0.7`
  - `top_p=0.6`
  - `top_k=20`
  - `repetition_penalty=1.05`
  - `max_output_tokens=4096`
- LM Studio 原生接口不支持的 `reasoning` / `repetition_penalty` 等字段会按 400 报错自动移除后重试。
- 新增本地离线参考文件：
  - `references/hy-mt3-task-examples.md`
  - 包含官方 8 类任务模板和 paper2zh 固定 prompt 契约 v1。
- `local` 现在也像 `next` 一样自动放行纯标签/单位/缩写；混合大小写缩写也能正确 passthrough。
- 跨页/断词单元继续带上一段末尾和下一段开头，但只用于理解，不作为译文输出。

## 二、图、图注与多子图

- 过滤色标/比例尺小图，不再把 `PIV` / `DUST` 色标当成子图。
- 合并被 PDF 行尾拆开的子图 caption，例如：
  - `(b) ... Co-`
  - `rotating`
  先合成完整 caption 再翻译。
- 拆分「一个块挂了两个主图注」的情况，避免 Fig.15 / Fig.16 互相串图。
- 主图注边界按下一幅图的 `(a)` 或下一主图注切分，修复 Fig.17/18/19 这类多图连排。
- 带文字的子图注如 `(b) J = 0.50 - Inboard up` 现在能被正确识别为子图注，错位主图注会搬回上一组。
- 修复：
  - 双语的等价子图标签不再显示两遍；
  - grid 与主图注之间的 `PIV` / `DUST` 短标签行不再残留；
  - 表格里的上下标使用数学字体，script 列贴在基字符右侧；
  - `φ_/x` 这类带斜杠下标能正常渲染。

## 三、表格

- 中文版也调用表格公式渲染，不再出现裸 `$...$`。
- HTML 表格里的上下标统一转为 `<sub>` / `<sup>`，并加 `white-space:nowrap`，避免换行拆散。
- 分组表头识别重复列模式（如 3+3），补 `colspan`，由 MinerU 渲染器保留为 HTML 表格。
- 双语版表格单元格补回英文原文：
  - `English<br>中文`
- 表格吞标题/正文仍然在 prepare 阶段检测并拆分。

## 四、脚注、期刊与参考文献

- 页脚脚注按整块合并，不再被 hyperlink 切成英文/中文碎片。
- 文首自动补期刊与 DOI：
  - `期刊：Aerospace Science and Technology, 146 (2024) 108929`
  - `DOI：10.1016/j.ast.2024.108929`
  信息来自 MinerU metadata，不写死期刊名。
- 参考文献标题识别改为标题行正则，兼容：
  - `## References`
  - `## Bibliography`
  - `## 参考文献`
  - `## 参考`
  - `## 參考文獻`
- 中文版统一输出 `## 参考文献`，中英对照输出 `## References / 参考文献`。
- 即使本地模型把标题译成「参考」，也不会再把整段英文参考文献算进语言闸门。

## 五、解析兼容性

- MinerU 的 `image` 块混入 `chart_body/chart_caption/chart_footnote` 时，校验前自动归一化为 `image_*`。
- 反向的 `chart` 块混入 `image_*` 也继续兼容。
- 不修改 MinerU 源码，不手改解析文件，不放宽整个 pydantic schema。

## 六、质检

- 引用计数支持子图编号；图号集合一致时，允许 `Figs. 7(c) and 7(d)` 与 `图 7(c) 和图 7(d)` 的拆分差异，并记录 note。
- `sentence` 闸门跳过源文作者行和跨页续句。
- 新增/完善只读警告：
  - 表格可能吞入正文；
  - 接缝断词；
  - 术语未遵守；
  - 数字缺失；
  - 漏译/重复。
- `finish` 的布局美化失败不致死，会写入 `merge_notes.json` 和 `qa.json.notes`。

## 七、验证

本轮测试共 47 项：

- `test_middle_schema`：8；
- `test_layout`：7；
- `test_quality`：8；
- `test_terms`：9；
- `test_stitch`：3；
- `test_output_names`：3；
- `test_passthrough`：2；
- `test_local_retry`：2；
- `test_table_prose`：5。

此外用多篇真实论文验证了：

- 图表混用 schema；
- Fig.11/12 色标拆图；
- Fig.13 二级下标；
- Fig.15/16 主图注粘连；
- Fig.17/18/19 多图分组；
- Nomenclature 表格上下标；
- 分组表头 colspan；
- 页脚脚注碎片；
- 参考文献标题变体。

## 八、升级

1.3.0 → 1.3.1 只换脚本和本地参考文件，不重下依赖和模型：

- 覆盖 `skill\paper2zh\*`；
- 用旧目录 Python 跑 `install_skill.py`；
- 运行 `doctor.py --quick` 自检；
- `requirements.lock` 未变，模型不用重下。

## 九、下载

| 文件 | 大小 | SHA256 |
|---|---|---|
| `paper2zh-v1.3.1-win-x64-lite.zip` | 12.6 MB | `E6174B89BA21371FF77A6627FA6D9FF7CEE5A3C25E787229DCFC8576819291BD` |

## 十、已知限制

- MinerU 如果已经丢掉嵌套下标层级（例如把 `θ_{0_{75}}` 压成 `075`），paper2zh 不会猜回层级。
- 期刊/DOI 依赖 MinerU metadata；metadata 缺失时不会凭空补。
- 本地 7B 仍可能在长句、断词、术语一致性上出错；warnings 不是自动修复。
- 极老 Markdown 阅读器可能不支持部分 HTML/CSS 表格布局。
