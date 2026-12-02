# paper2zh v1.3.0

从 1.2.2 到 1.3.0，这一版重点不是“多翻几篇”，而是让大论文的流程更省、成品更可读。

## 一、大论文流程

### 纯标签/单位自动放行

`next` 不再把没有信息量的片段送进翻译队列：

- 子图编号；
- 纯单位/量纲；
- ISSN、ISBN、DOI、ORCID、arXiv；
- URL、邮箱；
- 全大写缩写；
- 纯符号。

它们会自动写入 `translations.jsonl`，并记录到 `<产物目录>\.passthrough.json`。
像 `xp`、`al`、`,min`、`,max` 这类可能被上下标切断、但仍需判断的碎片，**不会**自动放行。

### `next --brief`

每批只返回：

```text
uid / kind / continues_prev / continues_next / source
```

不再重复下发 `glossary` 和 `instructions`，多批连续翻译更省 token。

### 其他流程修正

- `remaining` 改为“本批之后剩余数”，另给 `remaining_total`；
- `qa.json` 增加 `issue_uids` 和 `gates.sentence.uids`，方便程序化重翻；
- `prepare` 未检测到本地模型时直接继续，不再要求询问。

## 二、输出可读性

- HTML 表格里的行内公式转成 `<sub>` / `<sup>`，符号表不再显示裸 `$...$`；
- 多子图按原图列数排，不再被自动布局改成别的列数；
- 一行两张图共用一个子图标题时，标签按**行**居中，不会变成每图一个；
- 无说明的 `(a)` 不再重复成 `(a) (a)`；
- 半栏图、网格图都有宽度和高度上限，宽屏能利用空间，半屏/竖屏不会一张图占满整屏；
- Word 导出同步使用多图表格和单图放大。

## 三、质检与术语

- `sentence` 闸门跳过 `continues_prev/next`，不再把已经接回的跨页断句误报；
- `count` 返回真实总数，不再被展示上限截断；
- 图注公式只校验集合，不因中文语序前置而退回；正文仍校验顺序；
- 机构地址（`Politecnico / via / 邮编`）不再被误判成作者行；
- 纯文本与 `$...$` 术语不能互换，SKILL 已写明；
- `GLOSSARY_VARIANTS` 从代码移除，改为可选的
  `<产物目录>\glossary_variants.json`；
- 代码、测试和 SKILL 中不再包含具体论文的作者名、图号、段号、单位或领域术语。

## 四、验证

- `test_layout`：7 项通过；
- `test_terms`：5 项通过；
- `test_quality`：4 项通过；
- `test_stitch`：3 项通过；
- `test_output_names`：3 项通过；
- `test_passthrough`：2 项通过；
- 样例论文与双栏论文均六项质检通过。

## 五、升级

1.2.2 → 1.3.0 仍然只换脚本，不重下依赖和模型：

- 按 `AI-INSTALL.md` 的「升级旧版本」操作；
- 覆盖 `skill\paper2zh\*` 和启动器；
- 用旧目录 Python 跑 `install_skill.py`；
- `doctor.py --quick` 自检；
- 只有 `requirements.lock` 变化时才需要 `bootstrap.py deps`，模型不用重下。

## 六、下载

| 文件 | 大小 | SHA256 |
|---|---|---|
| `paper2zh-v1.3.0-win-x64-lite.zip` | 12.6 MB | `47A0F3D78A7DF1C0550F30687996768CD1217F49C0A0AA612F6CC9EA91348B21` |
| `paper2zh-v1.3.0-win-x64-full.zip` | 1.94 GB | `077F2EAC21B6F31E52AAEB7F9DEFC9B0C402DCADE2973435087CD4E205E37C74` |

## 七、已知限制

- 自动放行是保守白名单，不覆盖所有“看起来像符号、实际有语义”的碎片；
- Markdown 阅读器对 HTML/CSS 支持不一致，网格布局在极老阅读器中可能退化为普通图片流；
- 句子完整性闸门是启发式的，复杂领域仍可能有误报或漏报；
- 术语变体需要用户自己维护 `glossary_variants.json`，代码不再内置领域词。
