# paper2zh v1.3.0

## 中文

这一版主要提升“成品能不能读”和大论文的流程效率。

### 新增

- **纯标签自动放行**：`(a)`、`(rad/s)`、`ISSN …`、URL/邮箱、`CFD` 这类信息量为零的
  unit 不再进入 `next` 队列，自动写入 `translations.jsonl`，并记录到 `.passthrough.json`。
  `xp`、`al`、`,min`、`,max`、`NACA 23015` 这类可能承载语义的碎片**不会**自动放行。
- **`next --brief`**：只输出 `uid / kind / flags / source`，不再每批重复
  `glossary` 和 `instructions`。
- **结构化 issue uid**：`qa.json` 增加 `issue_uids` 和 `gates.sentence.uids`，
  程序化重翻不用从中文里抠段号。

### 修复

- `sentence` 闸门跳过 `continues_prev/next`，不再把已经接回的跨页断句误报；
  `count` 返回真实总数。
- 图注公式只校验集合，不因中文条件前置而退回；正文仍校验顺序。
- HTML 表格内的 `$...$` 转成 `C<sub>P</sub>` / `V<sub>∞</sub>`，符号表不再显示裸 `$C_P$`。
- 多子图按原图列数排；一行两图共用 `(a)(b)(c)` 时只输出行标签；
  无说明的 `(a)` 不再重复成 `(a) (a)`。
- 机构地址（`Politecnico / via / 邮编`）不再被误判成作者行。
- `GLOSSARY_VARIANTS` 从代码移除，改为可选的
  `<产物目录>\glossary_variants.json`；不再内置测试论文的领域术语。
- 纯文本与 `$...$` 术语不能互换，SKILL 里已写清楚。

### 其他

- `remaining` 改为“本批之后剩余数”，另给 `remaining_total`。
- `prepare` 未检测到本地模型时直接继续，不再要求询问。
- 代码、测试、SKILL 中不再包含测试论文的作者名、图号、段号或领域术语。

## English

Focuses on output readability and large-paper workflow.

- Safe passthrough for zero-information labels/units/identifiers; `.passthrough.json` records them.
- `next --brief` omits repeated glossary/instructions.
- Structured `issue_uids` in `qa.json`.
- Sentence gate skips continuation units; caption formula order relaxed.
- Inline math inside HTML tables is rendered as HTML sub/sup.
- Row-level subfigure labels; duplicate fallback labels fixed.
- Institution addresses are not rewritten as authors.
- Glossary variants moved to optional `glossary_variants.json`; no paper-specific terms in code.


## 下载

| 文件 | 大小 | SHA256 |
|---|---|---|
| `paper2zh-v1.3.0-win-x64-lite.zip` | 12.6 MB | `47A0F3D78A7DF1C0550F30687996768CD1217F49C0A0AA612F6CC9EA91348B21` |
| `paper2zh-v1.3.0-win-x64-full.zip` | 1.94 GB | `077F2EAC21B6F31E52AAEB7F9DEFC9B0C402DCADE2973435087CD4E205E37C74` |
