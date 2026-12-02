# 复杂排版示例

这是一篇完全虚构的 3 页论文，专门用来压测 `paper2zh` 在简单单栏样例里遇不到的排版问题：

- 双栏正文 + 页眉；
- 3×3 九面板图，每个面板一个标签；
- 3 行 × 2 列六图组，每行共用一个图注；
- 带下标的 HTML 符号表；
- 独立公式和数据表；
- 作者/机构块和参考文献。

正文、数字和插图全部为虚构，没有从真实论文复制内容。PDF、文字和图片分别由 `source.html`、`make_figures.py` 和 Edge 生成。

## 运行结果

- 3 页，提取 15 张图，2 张表，1 个独立公式；
- 49 个翻译单元，收下 49 个，退回 0 个；参考文献按设计保留英文；
- 六项质检全部通过：
  `formula`、`image`、`table`、`citation`、`sentence`、`language`；
- 译文由当前在线模型完成，没有使用 LM Studio 或本地模型。

## 预览文件

- `preview.png` — 译文的 Markdown 渲染图，宽 1100 px；
- `preview-comparison-pdf-md.webp` — 左：原 PDF 第 1–2 页；右：对应译文 Markdown；
- `preview-showcase.webp` — 九面板和行级子图的细节放大图；
- `page-1.png` … `page-3.png` — 原 PDF 页面；
- `翻译结果/complex-demo/中文版.md`、`中英对照.md` — 最终产物；
- `translations.txt` — 实际提交的译文批文件。

## 复现步骤

```cmd
python make_figures.py

msedge --headless=new --disable-gpu --no-pdf-header-footer ^
  "--print-to-pdf=complex-demo.pdf" ^
  "file:///C:/Users/Yuan/Desktop/pdf2cn/pdf2zh/samples/complex-demo/source.html"

paper2zh.cmd prepare complex-demo.pdf
paper2zh.cmd next --agent --workdir "翻译结果\complex-demo" --limit 100 --json --out batch.json
paper2zh.cmd apply --workdir "翻译结果\complex-demo" --file translations.txt
paper2zh.cmd finish --workdir "翻译结果\complex-demo"
```

本示例使用 `paper2zh` 1.3.0 运行。
