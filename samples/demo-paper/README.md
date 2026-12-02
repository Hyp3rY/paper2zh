# 双栏合成示例论文

**本目录所有内容均为虚构。** 作者、单位、测量值和参考文献都是为了测试版式编造的，
不描述任何真实研究。

这份 4 页示例用来展示 `paper2zh` 处理复杂版式的能力：

- A4 双栏正文，通栏标题和摘要；
- 每页独立的页眉、页脚和页码；
- 6 个行间公式（分数、积分、极限、范数）；
- 4 张位图：框图、折线图、柱状图、热力图；
- 2 张带拆分表头的表格；
- 行内数学符号；
- 在线模型输出保留双语对照（`中英对照.md`）。

## 文件说明

| 文件 | 用途 |
|---|---|
| `source.html` | 论文的 HTML 源文件：A4 页面、CSS 双栏、MathML 公式，插图用 PNG |
| `make_figures.py` | 用 Pillow 生成四张插图 |
| `demo-paper.pdf` | 生成出来的 4 页 PDF |
| `preview-source.png` | PDF 第 1 页的截图 |
| `preview-online.png` | 在线模型 `中英对照.md` 的渲染截图 |
| `preview-comparison-online.webp` | 原 PDF / 在线版 双列对比 |
| `preview-detail.webp` | 插图和公式的放大细节对比 |
| `翻译结果/demo-paper/中英对照.md` | 在线模型输出的中英对照 |

译文通过了公式、图片、表格、引用、句子完整、语言六项质检，77 段一次收齐。

## 效果

整体对比（左：原 PDF；右：在线模型）：

![原 PDF / 在线版对比](preview-comparison-online.webp)

插图和公式放大：

![插图和公式细节](preview-detail.webp)

## 怎么复现

```powershell
# 1. 生成四张插图
python make_figures.py

# 2. 用 Edge 把 HTML 打成 PDF（不需要 LaTeX）
& "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" `
  --headless=new --disable-gpu --no-pdf-header-footer `
  --print-to-pdf="demo-paper.pdf" `
  "file:///C:/path/to/samples/demo-paper/source.html"

# 3. 跑 paper2zh，翻译在线版
paper2zh.cmd prepare "demo-paper.pdf"
paper2zh.cmd next --agent --workdir "<产物目录>"
# ... 按批提交译文 ...
paper2zh.cmd finish --workdir "<产物目录>"

```

截图用的预览 HTML 由 `make_preview.py` 从 `中英对照.md` 生成，
使用 `latex2mathml` + `markdown-it`，不依赖外部 CDN。

## 说明

- PDF 是 HTML 经 Chromium 打印生成的，不是 LaTeX；这样不用装 TeX 也能复现。
- 双栏版式拆成了独立的页面容器，所以每一页都能带自己的页眉页脚。
- 示例刻意做得小，它只是版式冒烟测试，不是评测基准集。
- 生成于 2026-11-19；示例图更新于 2026-12-02，使用 `paper2zh` 1.3.0。
