#!/usr/bin/env python3
"""middle_json 读写的共用工具。

MinerU 4.2 的 middle_json 是 pydantic 严格模型（docvortex.schema.MiddleJson），
结构是 pages[].blocks[].content[]，其中 content 可能是：
  - 行内条目列表（text / equation_inline / hyperlink ...）
  - 一个 HTML 字符串（table_body）
  - 一个 LaTeX 字符串（equation）

这里集中处理「哪些块要翻」「怎么拼成原文」「怎么把译文写回去」，
seg / merge / qa 都只调这一层，避免三处各写一套规则。

翻译单元（Unit）的粒度：
  - 纯文字段：整个块一次翻完，行内公式拼成 $...$ 保留在原位，译文再按 $...$ 拆回去；
  - 块里夹了超链接等特殊条目：按「连续的文字/公式段」分段翻，特殊条目原样留在中间；
  - 表格：只翻 HTML 里的文本节点，标签骨架一个字都不动（QA 会比对骨架）。
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

# MinerU / PDF Symbol 字体常把字符抽成 Unicode 私有区（U+F000 附近）。
# 这些不是论文内容，而是字体编码；渲染前统一映射回标准 Unicode。
SYMBOL_PUA_MAP = {
    "\uf02d": "−", "\uf03c": "<", "\uf03d": "=", "\uf03e": ">",
    "\uf061": "α", "\uf062": "β", "\uf063": "χ", "\uf064": "δ",
    "\uf065": "ε", "\uf066": "φ", "\uf067": "γ", "\uf068": "η",
    "\uf069": "ι", "\uf06a": "ϑ", "\uf06b": "κ", "\uf06c": "λ",
    "\uf06d": "μ", "\uf06e": "ν", "\uf06f": "ο", "\uf070": "π",
    "\uf071": "θ", "\uf072": "ρ", "\uf073": "σ", "\uf074": "τ",
    "\uf075": "υ", "\uf076": "ϖ", "\uf077": "ω", "\uf078": "ξ",
    "\uf079": "ψ", "\uf07a": "ζ", "\uf0a3": "≤", "\uf0a5": "∞",
    "\uf0b0": "°", "\uf0b1": "±", "\uf0b4": "×", "\uf0b7": "•",
    "\uf0d6": "∂", "\uf0d7": "÷",
}
_SYMBOL_PUA_TABLE = str.maketrans(SYMBOL_PUA_MAP)
SYMBOL_PUA_HTML_MAP = dict(SYMBOL_PUA_MAP)
SYMBOL_PUA_HTML_MAP.update({"\uf03c": "&lt;", "\uf03e": "&gt;"})
_SYMBOL_PUA_HTML_TABLE = str.maketrans(SYMBOL_PUA_HTML_MAP)


def normalize_private_use_symbols(value: Any, *, html_context: bool = False) -> Any:
    """递归归一化 Symbol 字体私有区码；HTML 表格内的 < > 要转义。"""
    if isinstance(value, str):
        table = _SYMBOL_PUA_HTML_TABLE if html_context else _SYMBOL_PUA_TABLE
        return value.translate(table)
    if isinstance(value, list):
        return [normalize_private_use_symbols(item, html_context=html_context)
                for item in value]
    if isinstance(value, dict):
        is_table_body = value.get("type") == "table_body"
        return {
            key: normalize_private_use_symbols(
                item, html_context=html_context or (is_table_body and key == "content"))
            for key, item in value.items()
        }
    return value


# 会翻译的块（按提示词 4.3）
TRANSLATABLE_BLOCK_TYPES = {
    "text": "paragraph",
    "paragraph_title": "heading",
    "doc_title": "heading",
    "page_footnote": "footnote",
}

# 目录（index）与列表（list）的正文在**嵌套子块**里，单独处理
NESTED_TEXT_BLOCK_TYPES = {"index": "list_item", "list": "list_item"}

# 明确不翻译、也不许碰的块
SKIP_BLOCK_TYPES = {
    "equation",      # 行间公式：可能是 LaTeX，也可能只有图片兜底，一个字节都不许动
    "ref_text",      # 参考文献条目
    "page_number",   # 页码（不渲染）
    "header",        # 页眉（不渲染）
    "aside_text",    # 侧边水印（不渲染）
    "footer",        # 页脚（不渲染）
    "code",          # 代码块
    "algorithm",     # 算法伪代码
}

# 这些块里的 caption 要翻，但块本体（图片/表格）不动
VISUAL_BLOCK_TYPES = {"image", "chart", "table"}

CAPTION_ITEM_TYPES = {"image_caption", "table_caption", "chart_caption", "table_footnote"}

# 参与「整段翻译」的行内条目类型
TRANSLATABLE_SPAN_TYPES = {"text", "equation_inline"}


PASSTHROUGH_LABEL_RE = re.compile(r"^[（(]\s*[a-zA-Z0-9]{1,3}\s*[)）]$")
PASSTHROUGH_ID_RE = re.compile(
    r"^(?:ISSN|ISBN|DOI|ORCID|arXiv|PMID|PMC|NCT|ISO|IEC)\b", re.I
)
PASSTHROUGH_URL_RE = re.compile(
    r"^(?:https?://|www\.|10\.\d{4}/|[\w.+-]+@[\w-]+\.[\w.]+)", re.I
)
PASSTHROUGH_SYMBOL_RE = re.compile(r"^[\s\d.,;:()（）\[\]°%+\-/]+$")
PASSTHROUGH_UNIT_RE = re.compile(
    r"^[（(]?\s*(?:[A-Za-z]{1,5}/[A-Za-z0-9³²·*]+|[A-Z][A-Za-z]{0,2}|[°%]C?)\s*[)）]?$"
)


def is_passthrough_unit(text: str, kind: str = "") -> bool:
    """只放行信息量为零的标签/单位/标识符；不放 xp/al/,min/,max。"""
    value = str(text).strip()
    if not value or len(value) > 80:
        return False
    if PASSTHROUGH_LABEL_RE.match(value):
        return True
    if PASSTHROUGH_UNIT_RE.match(value):
        return True
    if PASSTHROUGH_ID_RE.match(value):
        return True
    if PASSTHROUGH_URL_RE.match(value):
        return True
    if PASSTHROUGH_SYMBOL_RE.match(value):
        return True
    # 单个希腊字母、或「字母_下标」这类纯符号
    if re.fullmatch(r"[Α-Ωα-ωΔδ]|[A-Za-z]_[A-Za-z0-9]+", value):
        return True
    # 全大写缩写，或大小写混合但含 ≥2 个大写字母的短标识符；
    # 不碰 xp/al 这种纯小写碎片。
    if re.fullmatch(r"[A-Z][A-Z0-9-]{1,7}", value):
        return True
    if re.fullmatch(r"[A-Za-z0-9-]{2,12}", value) and len(re.findall(r"[A-Z]", value)) >= 2:
        return True
    return False


@dataclass
class Unit:
    """一个翻译单元：一段可以独立翻译、独立回填的文字。"""

    uid: str
    page: int
    block_type: str
    kind: str
    source: str
    formulas: list[str] = field(default_factory=list)
    chars: int = 0
    group: int = -1      # 块内第几个文字段（-1 表示整个块 / 表格单元格）
    start: int = -1      # 在行内条目列表中的起止下标（含头不含尾）
    end: int = -1
    continues_prev: bool = False   # 与上一段是同一句（PDF 分页/分块切断）
    continues_next: bool = False
    passthrough: bool = False      # 纯标签/单位/标识符，不送翻译模型
    word_break: bool = False       # 本段末尾的英文单词被 PDF 断词截断
    word_break_prev: bool = False  # 上一段末尾的单词在本段开头继续

    def to_dict(self) -> dict[str, Any]:
        return {
            "uid": self.uid,
            "page": self.page,
            "block_type": self.block_type,
            "kind": self.kind,
            "source": self.source,
            "formulas": self.formulas,
            "chars": self.chars,
            "group": self.group,
            "start": self.start,
            "end": self.end,
            "continues_prev": self.continues_prev,
            "continues_next": self.continues_next,
            "passthrough": self.passthrough,
            "word_break": self.word_break,
            "word_break_prev": self.word_break_prev,
        }


# ---------------------------------------------------------------- 载入 / 保存


def load_raw(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def normalize_visual_caption_types(raw: dict) -> int:
    """兼容 MinerU 在 image/chart 块之间混用子类型的情况。

    ImageBlock 只接受 image_body/image_caption/image_footnote；
    ChartBlock 只接受 chart_body/chart_caption/chart_footnote。
    实际 PDF 解析中两边都可能混入对方的子类型；这里在 pydantic 校验前
    按父块类型归一化，避免整篇解析完成后卡在分块阶段。
    """
    pairs = {
        "image": {
            "chart_body": "image_body",
            "chart_caption": "image_caption",
            "chart_footnote": "image_footnote",
        },
        "chart": {
            "image_body": "chart_body",
            "image_caption": "chart_caption",
            "image_footnote": "chart_footnote",
        },
    }
    changed = 0
    for page in raw.get("pages", []) or []:
        for block in page.get("blocks", []) or []:
            mapping = pairs.get(block.get("type"))
            if not mapping:
                continue
            for item in block.get("content", []) or []:
                if not isinstance(item, dict):
                    continue
                kind = item.get("type")
                if kind in mapping:
                    item["type"] = mapping[kind]
                    changed += 1
    return changed


def _group_crop_bbox(page, blocks, positions):
    """多子图组的总裁剪框；包含子图 caption，但排除整图主图注。"""
    boxes = []
    main_boxes = []
    for pos in positions:
        block = blocks[pos]
        if getattr(block, "type", None) not in {"image", "chart"}:
            continue
        if getattr(block, "bbox", None):
            boxes.append(tuple(block.bbox))
        for item in getattr(block, "content", []) or []:
            if getattr(item, "type", None) not in {"image_caption", "chart_caption"}:
                continue
            bbox = getattr(item, "bbox", None)
            if not bbox:
                continue
            text, _ = build_source(spans_of(item) or [])
            text = text.strip()
            if re.match(r"^(?:Fig\.|Figure|图)\s*\d+", text, re.I):
                main_boxes.append(tuple(bbox))
                continue
            if text:
                boxes.append(tuple(bbox))
    if not boxes:
        return None
    x0 = min(box[0] for box in boxes)
    y0 = min(box[1] for box in boxes)
    x1 = max(box[2] for box in boxes)
    y1 = max(box[3] for box in boxes)
    # 给字形留一点边；上方若紧邻上一幅主图注，不要把上一行裁进来。
    x0 = max(0.0, x0 - 0.004)
    x1 = min(1.0, x1 + 0.004)
    top = max(0.0, y0 - 0.004)
    prev_main = [box for box in main_boxes
                 if box[3] <= y0 + 0.004 and box[3] > y0 - 0.04]
    if prev_main:
        top = max(top, max(box[3] for box in prev_main) + 0.001)
    bottom = min(1.0, y1 + 0.003)
    next_main = [box for box in main_boxes
                 if box[1] >= y1 - 0.004 and box[1] < y1 + 0.04]
    if next_main:
        bottom = min(bottom, min(box[1] for box in next_main) - 0.001)
    if bottom <= top:
        bottom = min(1.0, top + 0.05)
    return [max(0.0, x0), max(0.0, top), min(1.0, x1), min(1.0, bottom)]


def _main_caption_anchors(page):
    """收集一页上的整图主图注：嵌套 caption 和独立文本 caption。"""
    anchors = []
    blocks = list(page.blocks or [])
    for pos, block in enumerate(blocks):
        kind = getattr(block, "type", None)
        if kind in {"image", "chart"}:
            for item in getattr(block, "content", []) or []:
                if getattr(item, "type", None) not in {"image_caption", "chart_caption"}:
                    continue
                text, _ = build_source(spans_of(item) or [])
                text = text.strip()
                if re.match(r"^(?:Fig\.|Figure|图)\s*\d+", text, re.I):
                    bbox = getattr(item, "bbox", None) or getattr(block, "bbox", None)
                    if bbox:
                        anchors.append({"top": float(bbox[1]), "bottom": float(bbox[3]),
                                        "bbox": tuple(bbox), "block": pos})
        elif kind in {"text", "paragraph_title"}:
            text, _ = build_source(spans_of(block) or [])
            text = text.strip()
            if re.match(r"^(?:Fig\.|Figure|图)\s*\d+", text, re.I):
                bbox = getattr(block, "bbox", None)
                if bbox:
                    anchors.append({"top": float(bbox[1]), "bottom": float(bbox[3]),
                                    "bbox": tuple(bbox), "block": pos})
    anchors.sort(key=lambda item: item["top"])
    return anchors


def _caption_visual_group(page, caption, previous_bottom):
    """主图注上方、同一横向区域的视觉块；未分配且不越到上一幅图。"""
    blocks = list(page.blocks or [])
    selected = []
    caption_box = caption["bbox"]
    for pos, block in enumerate(blocks):
        if getattr(block, "type", None) not in {"image", "chart"}:
            continue
        bbox = _bbox_of(block)
        if not bbox:
            continue
        if bbox[3] > caption["top"] + 0.004:
            continue
        if bbox[1] < previous_bottom - 0.004:
            continue
        overlap = min(bbox[2], caption_box[2]) - max(bbox[0], caption_box[0])
        if overlap <= 0.02:
            continue
        selected.append((pos, block))
    return selected


def prepare_figure_crops(pdf_path, source_dir, mj) -> dict[str, dict]:
    """按主图注锚点多子图：从最早图块到主图注上沿裁一张原排版图。

    caption 可以嵌套在图片块里，也可以是独立 text 块；不依赖图组网格。
    找不到 PDF / 裁剪失败时返回空映射，finish 自动回退网格。
    """
    try:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(str(pdf_path))
    except Exception:
        try:
            (Path(source_dir) / "figure_crops.json").write_text(
                json.dumps({}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        return {}
    out_dir = Path(source_dir) / "images" / "figures"
    out_dir.mkdir(parents=True, exist_ok=True)
    crops: dict[str, dict] = {}
    try:
        for page in mj.pages:
            blocks = list(page.blocks or [])
            anchors = _main_caption_anchors(page)
            used: set[int] = set()
            previous_bottom = 0.0
            for caption in anchors:
                selected = [(pos, block) for pos, block in
                            _caption_visual_group(page, caption, previous_bottom)
                            if pos not in used]
                if len(selected) < 2:
                    previous_bottom = max(previous_bottom, caption["bottom"])
                    continue
                positions = [pos for pos, _ in selected]
                boxes = []
                sources = []
                for pos, block in selected:
                    boxes.append(tuple(block.bbox))
                    src = _image_source(block)
                    if src:
                        sources.append(str(src))
                    for item in getattr(block, "content", []) or []:
                        if getattr(item, "type", None) not in {"image_caption", "chart_caption"}:
                            continue
                        text, _ = build_source(spans_of(item) or [])
                        if getattr(item, "bbox", None) and not re.match(
                                r"^(?:Fig\.|Figure|图)\s*\d+", text.strip(), re.I):
                            boxes.append(tuple(item.bbox))
                caption_box = caption["bbox"]
                x0 = min([box[0] for box in boxes] + [caption_box[0]]) - 0.004
                x1 = max([box[2] for box in boxes] + [caption_box[2]]) + 0.004
                top = max(0.0, min(box[1] for box in boxes) - 0.004)
                if previous_bottom:
                    top = max(top, previous_bottom + 0.001)
                bottom = min(1.0, caption["top"] - 0.001)
                if bottom <= top:
                    previous_bottom = max(previous_bottom, caption["bottom"])
                    continue
                key = f"{page.page_idx}:{min(positions)}:{max(positions)}"
                if key in crops:
                    continue
                try:
                    pdf_page = pdf[page.page_idx]
                    width, height = pdf_page.get_size()
                    pix = pdf_page.render(scale=3.0).to_pil()
                    crop = pix.crop((int(x0 * width * 3), int(top * height * 3),
                                     int(x1 * width * 3), int(bottom * height * 3)))
                    name = f"page_{page.page_idx}_{min(positions)}_{max(positions)}.png"
                    crop.save(out_dir / name)
                    crops[key] = {
                        "crop": f"images/figures/{name}",
                        "sources": sorted(set(sources)),
                        "bbox": [round(x0, 6), round(top, 6),
                                 round(x1, 6), round(bottom, 6)],
                    }
                    used.update(positions)
                except Exception:
                    pass
                previous_bottom = max(previous_bottom, caption["bottom"])
    finally:
        try:
            pdf.close()
        except Exception:
            pass
    try:
        (Path(source_dir) / "figure_crops.json").write_text(
            json.dumps(crops, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    return crops


def load_middle(raw_or_path):
    """返回 pydantic MiddleJson；传入 dict 或路径都可以。"""
    from mineru.types import MiddleJson

    raw = load_raw(raw_or_path) if isinstance(raw_or_path, Path) else raw_or_path
    if isinstance(raw, dict):
        normalize_visual_caption_types(raw)
        raw = normalize_private_use_symbols(raw)
    return MiddleJson.model_validate(raw)


def dump_middle(mj, path: Path) -> None:
    """序列化写回。

    必须 skip_defaults=True：全量序列化会给嵌套子块补上 `continues_prev: null`，
    而 schema 的 `_validate_page_tree` 明确禁止嵌套块携带该字段，
    回读时直接 `ValidationError`（实测：含目录的论文 finish 必崩）。
    """
    payload = mj.to_dict(skip_defaults=True) if hasattr(mj, "to_dict") else mj.model_dump(mode="json", exclude_defaults=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


# 图片默认显示宽度：按 bbox 相对页宽折算成像素，避免预览里铺满一整屏。
# A4 宽 8.27in ≈ 794px（96dpi），两栏论文的单个图约 0.3–0.5 页宽。
PAGE_WIDTH_PX = 794
MIN_IMAGE_PX = 140
MAX_IMAGE_PX = 760
# 双栏论文里的半栏图，在单栏 Markdown 里放大到接近正文宽；
# 720px 是给宽屏的上限，避免在 2K/4K 屏上大得离谱。
COLUMN_FIGURE_RATIO = 0.70
EXPANDED_IMAGE_PX = 480
GRID_IMAGE_MAX_PX = 480


def _image_source(block: Any) -> str:
    """img 块/图表块/公式兜底块里取图片路径。"""
    direct = getattr(block, "image_path", None)
    if isinstance(direct, str) and direct:
        return direct
    for item in getattr(block, "content", None) or []:
        path = getattr(item, "image_path", None)
        if isinstance(path, str) and path:
            return path
    return ""


def make_image_renderer():
    """返回给 MarkdownRenderOptions 的图片回调。

    默认输出 `<img width=…>`：宽度按块 bbox 的页宽占比折算，和 PDF 里看到的比例一致。
    预览器不会再把一张半栏图放大成整屏。设 PAPER2ZH_PLAIN_IMAGES=1 可退回 `![](...)`。
    """
    import html as _html
    import os

    plain = os.environ.get("PAPER2ZH_PLAIN_IMAGES", "").strip() not in ("", "0", "false")
    expand = os.environ.get("PAPER2ZH_FIGURE_EXPAND", "1").strip() not in ("0", "false", "no")

    def renderer(block: Any) -> str:
        source = _image_source(block)
        if not source:
            return ""
        if plain:
            return f"![]({source})"
        width = 0.0
        bbox = getattr(block, "bbox", None)
        if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
            try:
                width = float(bbox[2]) - float(bbox[0])
            except (TypeError, ValueError):
                width = 0.0
        if width <= 0:
            width = 0.8
        if expand and width < COLUMN_FIGURE_RATIO:
            cap = f"min(100%,{EXPANDED_IMAGE_PX}px)"
        else:
            cap = "100%"
        style = (f' style="width:100%;max-width:min(100%,max(480px,45vw));'
                 'max-height:min(42vh,420px);object-fit:contain;height:auto"')
        # alt 留空：图注里常带 $…$ 与图表引用，
        # 塞进 alt 会被公式/引用闸门重复计数（实测 fig 29→32、行内 $ 90→92）。
        return f'<img src="{_html.escape(source, quote=True)}"{style} alt="">'

    return renderer


SUBFIGURE_RE = re.compile(r"^[（(]\s*[a-zA-Z0-9]{1,3}\s*[)）]$")
SUBFIGURE_PREFIX_RE = re.compile(r"^[（(]\s*[a-zA-Z]\s*[)）]")


def _looks_like_subfigure(label: str) -> bool:
    text = label.strip()
    if not text or "Fig" in text or "图 " in text or "图." in text:
        return False
    return bool(SUBFIGURE_PREFIX_RE.match(text))


def _is_subfigure_caption(item: Any) -> bool:
    """`(a)` 这类子图注。译文里可能被写成「子图（a）」，所以两个括号都认。"""
    if getattr(item, "type", None) not in {"image_caption", "chart_caption"}:
        return False
    spans = spans_of(item) or []
    text, _ = build_source(spans)
    return bool(SUBFIGURE_PREFIX_RE.match(text.strip()))


def _visual_bbox(block: Any) -> tuple[float, float, float, float] | None:
    raw = getattr(block, "bbox", None)
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        return None
    try:
        return tuple(float(value) for value in raw)  # type: ignore[return-value]
    except (TypeError, ValueError):
        return None


GREEK = {
    "Delta": "Δ", "delta": "δ", "alpha": "α", "beta": "β", "gamma": "γ",
    "rho": "ρ", "mu": "μ", "omega": "ω", "sigma": "σ", "lambda": "λ",
    "theta": "θ", "phi": "φ", "psi": "ψ", "circ": "°", "times": "×",
    "varDelta": "Δ", "varGamma": "Γ", "varTheta": "Θ", "varLambda": "Λ",
    "varSigma": "Σ", "varPhi": "Φ", "varPsi": "Ψ", "varOmega": "Ω",
    "varalpha": "α", "varbeta": "β", "vargamma": "γ", "vardelta": "δ",
    "cdot": "·", "infty": "∞", "leq": "≤", "geq": "≥", "approx": "≈",
}


def _label_plain(text: str) -> str:
    """把子图注里的简单 LaTeX 转成可读 Unicode；只用于网格标签。"""
    text = text.replace("$", "").strip()
    accents = {"dot": "\u0307", "ddot": "\u0308", "hat": "\u0302",
               "bar": "\u0304", "tilde": "\u0303"}
    def accent(match):
        return match.group(2) + accents.get(match.group(1), "")
    text = re.sub(r"\\(dot|ddot|hat|bar|tilde)\{([^{}]*)\}", accent, text)
    text = re.sub(r"\\(?:mathrm|text|mathbf|mathit)\{([^{}]*)\}", r"\1", text)
    text = re.sub(r"\\[a-zA-Z]+", lambda m: GREEK.get(m.group(0)[1:], m.group(0)[1:]), text)
    text = text.replace("{", "").replace("}", "")
    text = text.replace("^°", "°")
    text = re.sub(r"-\s+(?=[A-Za-z])", "-", text)
    text = re.sub(r"(?<![A-Za-z])dy(?![A-Za-z])", "d_y", text)
    text = re.sub(r"(?<![A-Za-z])α[pP](?![A-Za-z])", "α_P", text)
    text = re.sub(r"([ΔΓΘΛΣΦΨΩαβγδθλμνρσφχψω])\s+(?=[A-Za-zΔΓΘΛΣΦΨΩαβγδθλμνρσφχψω])", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def _caption_groups(block) -> list[str]:
    """把同一子图被拆成多行的 caption 合回去；跳过短噪声标签。"""
    groups: list[str] = []
    current = ""
    for raw in _caption_texts(block):
        text = " ".join(str(raw).split())
        if not text:
            continue
        if re.fullmatch(r"[A-Z][A-Z0-9-]{1,7}", text):
            continue
        if re.match(r"^[（(][a-zA-Z]\s*[)）]", text):
            if current:
                groups.append(current)
            current = text
        elif re.match(r"^(?:Fig\.|Figure|图)", text, re.I):
            if current:
                groups.append(current)
                current = ""
            groups.append(text)
        elif current:
            current = current + text if current.endswith("-") else current + " " + text
        else:
            current = text
    if current:
        groups.append(current)
    return groups


def _label_suffix(text: str) -> tuple[str, str]:
    """拆出开头的 (a) 和后面的说明。"""
    match = re.match(r"^[（(]\s*([a-zA-Z])\s*[)）]\s*(.*)$", text.strip())
    if not match:
        return "", _label_plain(text)
    return match.group(1).lower(), _label_plain(match.group(2))


def _label_equivalent(left: str, right: str) -> bool:
    """判断中英标签是否只是排版差异；相同则不要显示两遍。"""
    def norm(value: str) -> str:
        value = re.sub(r"\s+", "", str(value))
        value = value.replace("$", "").replace("\\", "")
        return value.casefold()

    return bool(left and right and norm(left) == norm(right))


def _label_caption_text(text: str, bilingual: bool = False) -> str:
    """双语的图注单元是「English\n\n中文」，标签合并成中文 / English。"""
    if not bilingual:
        return text
    if "\n\n" in text:
        first, last = text.split("\n\n", 1)
        first_letter, first_suffix = _label_suffix(first)
        last_letter, last_suffix = _label_suffix(last)
        if first_letter and first_letter == last_letter:
            if _label_equivalent(first_suffix, last_suffix):
                return f"({first_letter}) {last_suffix}"
            return f"({first_letter}) {last_suffix} / {first_suffix}"
        return last if last_letter else text
    # rebuild_spans 可能把两段压成同一行：`(a) English (a) 中文`
    match = re.match(
        r"^\s*[（(]([a-zA-Z])[)）]\s*(.*?)\s*[（(]\1[)）]\s*(.*)$",
        text, re.S,
    )
    if match:
        left, right = match.group(2), match.group(3)
        if _label_equivalent(left, right):
            return f"({match.group(1)}) {right}"
        return f"({match.group(1)}) {right} / {left}"
    return text


def _label_html(text: str) -> str:
    """子图标签转 HTML：保留下标/上标。"""
    import html as _html

    escaped = _html.escape(text, quote=True)
    escaped = re.sub(r"_\{([^{}]+)\}", r"<sub>\1</sub>", escaped)
    escaped = re.sub(r"_([A-Za-z0-9∞/,.+\-]+)", r"<sub>\1</sub>", escaped)
    escaped = re.sub(r"\^\{([^{}]+)\}", r"<sup>\1</sup>", escaped)
    escaped = re.sub(r"\^([A-Za-z0-9]+)", r"<sup>\1</sup>", escaped)

    def stack_scripts(match):
        sub, sup = match.group(1), match.group(2)
        cell = 'padding:0;border:none;line-height:1'
        return ('<table style="display:inline-table;vertical-align:middle;font-size:65%;'
                'line-height:1;border:none;border-collapse:collapse;margin-left:1px;'
                'white-space:nowrap">'
                f'<tr><td style="{cell}">{sup}</td></tr>'
                f'<tr><td style="{cell}">{sub}</td></tr></table>')

    escaped = re.sub(r"<sub>([^<]+)</sub><sup>([^<]+)</sup>", stack_scripts, escaped)
    return escaped


TABLE_HTML_RE = re.compile(r"<table\b.*?</table>", re.S | re.I)
TABLE_MATH_RE = re.compile(r"\$(.+?)\$", re.S)
TABLE_TD_RE = re.compile(r"<td>(.*?)</td>", re.S | re.I)
MATH_FONT_STYLE = ("font-family:\'Cambria Math\',\'STIX Two Math\',"
                   "\'Latin Modern Math\',serif;font-style:italic;white-space:nowrap")
SINGLE_SYMBOL_RE = re.compile(r"^\s*(?:[A-Za-z]|[Α-ω])\s*$")


def _style_plain_symbols(table: str) -> str:
    def cell_repl(match):
        inner = match.group(1)
        if "<" in inner or not SINGLE_SYMBOL_RE.fullmatch(inner):
            return match.group(0)
        return f'<td><span style="{MATH_FONT_STYLE}">{inner}</span></td>'
    return TABLE_TD_RE.sub(cell_repl, table)


def render_table_math(md: str) -> str:
    """表格里的 $...$ 交给 Markdown 不会渲染；转成简单 HTML 上下标。

    同时处理 HTML 表格和 MinerU 输出的 Markdown pipe 表格。
    """
    def math_repl(inner):
        body = _label_html(_label_plain(inner.group(1)))
        return f'<span style="{MATH_FONT_STYLE}">{body}</span>'

    def table_repl(match):
        table = TABLE_MATH_RE.sub(math_repl, match.group(0))
        return _style_plain_symbols(table)

    md = TABLE_HTML_RE.sub(table_repl, md)
    lines: list[str] = []
    for line in md.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            line = TABLE_MATH_RE.sub(math_repl, line)
        lines.append(line)
    return "".join(lines)


def _grid_html(cells: list[dict], captions: dict[str, str] | None = None) -> str:
    """把同页、同一图组的子图排成响应式网格。

    先按 top 分行、行内按 left 排；列数沿用原图（3×3 不会被压成 2 列）。
    若标签数等于行数（如每行两张图共用 (a)(b)(c)），标签按行居中；
    否则按每张图重新编号并补齐说明。
    """
    import html as _html

    rows: list[list[dict]] = []
    for cell in sorted(cells, key=lambda item: item["top"]):
        if rows and abs(cell["top"] - rows[-1][0]["top"]) <= 0.035:
            rows[-1].append(cell)
        else:
            rows.append([cell])
    for row in rows:
        row.sort(key=lambda item: item["left"])
    ordered = [cell for row in rows for cell in row]

    row_level = bool(
        captions
        and len(rows) > 1
        and len(captions) == len(rows)
        and len(ordered) > len(rows)
    )
    if not row_level and (captions or any(cell.get("label") for cell in ordered)):
        for index, cell in enumerate(ordered):
            if index >= 26:
                continue
            letter = chr(ord('a') + index)
            suffix = (captions or {}).get(letter, "")
            if not suffix:
                _, suffix = _label_suffix(cell.get("label", ""))
            if not suffix and cell.get("fallback"):
                _, suffix = _label_suffix(cell["fallback"])
            cell["label"] = f"({letter})" + (f" {suffix}" if suffix else "")

    cols = max(len(row) for row in rows) if rows else 1
    parts = [f'<div style="display:grid;grid-template-columns:repeat({cols},minmax(0,1fr));'
             'gap:10px;align-items:start;justify-content:center;max-width:1400px;margin:0 auto">']

    def add_image(cell: dict) -> None:
        src = _html.escape(cell["src"], quote=True)
        parts.append('<div style="text-align:center;min-width:0">')
        parts.append(f'<img src="{src}" style="width:100%;max-width:min(100%,640px);'
                     'max-height:min(38vh,380px);object-fit:contain;height:auto" alt="">')
        if not row_level:
            label = _label_html(cell.get("label", ""))
            if label:
                parts.append(f'<div style="font-size:90%;color:#555;margin-top:2px">{label}</div>')
        parts.append("</div>")

    if row_level:
        for row_index, row in enumerate(rows):
            for cell in row:
                add_image(cell)
            letter = chr(ord('a') + row_index)
            suffix = (captions or {}).get(letter, "")
            if not suffix and row:
                _, suffix = _label_suffix(row[0].get("label", ""))
            if not suffix and row and row[0].get("fallback"):
                _, suffix = _label_suffix(row[0]["fallback"])
            label = f"({letter})" + (f" {suffix}" if suffix else "")
            parts.append(
                f'<div style="grid-column:1/-1;text-align:center;font-size:90%;'
                f'color:#555;margin:0 0 4px">{_label_html(label)}</div>'
            )
    else:
        for cell in ordered:
            add_image(cell)
    parts.append("</div>")
    return "".join(parts)


def _bbox_of(block) -> tuple[float, float, float, float] | None:
    bbox = getattr(block, "bbox", None)
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return None
    try:
        return tuple(float(value) for value in bbox)  # type: ignore[return-value]
    except (TypeError, ValueError):
        return None


def _bbox_close(a, b, gap: float = 0.025) -> bool:
    """两个图块是否属于同一组：横向或纵向间距不超过一页的 2.5%。"""
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    dx = max(bx1 - ax2, ax1 - bx2, 0.0)
    dy = max(by1 - ay2, ay1 - by2, 0.0)
    return dx <= gap and dy <= gap


def _caption_texts(block: Any) -> list[str]:
    texts = []
    for item in block.content or []:
        if getattr(item, "type", None) not in {"image_caption", "chart_caption"}:
            continue
        text, _ = build_source(spans_of(item) or [])
        texts.append(text.strip())
    return texts


def _has_main_caption(block: Any) -> bool:
    # 只认真正的整图图注；OCR 偶尔吞掉 (d) 前缀，
    # 不能把「无编号、但很长的子图说明」误判成主图注。
    return any(re.search(r"(?:Fig\.?|Figure|图)\s*\d+", text, re.I)
               for text in _caption_texts(block))


def _has_sub_caption(block: Any) -> bool:
    return any(_looks_like_subfigure(text) or
               (len(text) <= 8 and text.startswith(("(", "（")))
               for text in _caption_texts(block))


def detect_figure_grids(reference, label_reference=None, bilingual_labels=False) -> dict[tuple[int, int], dict]:
    """按原页面的图注边界识别多子图组。

    连续图片块先按「整图图注」切段；同一段内的 (a)(b)(c) 子图合成
    一个响应式网格。这样 4.2.1 那种 2×3、3×3 的图不会被图注拆成两半。
    """
    plan: dict[tuple[int, int], dict] = {}
    label_blocks = {
        (page.page_idx, index): block
        for page in (label_reference or reference).pages
        for index, block in enumerate(page.blocks or [])
    }
    for page in reference.pages:
        blocks = list(page.blocks or [])
        index = 0
        while index < len(blocks):
            if getattr(blocks[index], "type", None) not in {"image", "chart"}:
                index += 1
                continue

            run: list[tuple[int, Any]] = []
            cursor = index
            while cursor < len(blocks) and getattr(blocks[cursor], "type", None) in {"image", "chart"}:
                run.append((cursor, blocks[cursor]))
                cursor += 1

            segments: list[list[tuple[int, Any]]] = []
            start = 0
            for position, (_, block) in enumerate(run):
                if position == start:
                    continue
                main = _has_main_caption(block)
                sub = _has_sub_caption(block)
                has_main = any(_has_main_caption(member) for _, member in run[start:position])
                first_sub = ""
                for text in _caption_texts(block):
                    match = re.match(r"^[（(]\s*([a-zA-Z])\s*[)）]", text.strip())
                    if match:
                        first_sub = match.group(1).lower()
                        break
                # 主图注挂在当前图最后一张上：若下一张从 (a) 开始，或先遇到
                # 下一幅主图注，就在当前张结束本组。
                if main and sub and first_sub != "a" and position + 1 < len(run):
                    next_letter = None
                    for _, following in run[position + 1:]:
                        texts = _caption_texts(following)
                        for text in texts:
                            match = re.match(r"^[（(]\s*([a-zA-Z])\s*[)）]", text.strip())
                            if match:
                                next_letter = match.group(1).lower()
                                break
                        if next_letter is not None:
                            break
                        if _has_main_caption(following):
                            next_letter = ""
                            break
                    if next_letter == "" or (next_letter and next_letter <= first_sub):
                        segments.append(run[start:position + 1])
                        start = position + 1
                        continue
                if main and sub and first_sub == "a" and position + 1 < len(run):
                    # 这一张同时带着上一幅图的整图图注和下一幅图的 (a)：
                    # 它是下一幅图的第一张，不能并进当前组。
                    segments.append(run[start:position])
                    start = position
                elif main and not sub and has_main:
                    # 连续两张各自带整图图注（如 Fig. X、Fig. Y）：
                    # 第二张开始新的一组，不能并排成一张。
                    segments.append(run[start:position])
                    start = position
                elif main and not sub:
                    # 前面已经有子图、当前才出现主图注：这是下一幅独立图。
                    if position > start and any(_has_sub_caption(member) for _, member in run[start:position]):
                        segments.append(run[start:position])
                        start = position
                    else:
                        # 当前组只有这一张主图注：到这里结束。
                        segments.append(run[start:position + 1])
                        start = position + 1
            if start < len(run):
                segments.append(run[start:])

            for segment in segments:
                if len(segment) < 2:
                    continue
                cells = []
                for block_index, block in segment:
                    bbox = _bbox_of(block)
                    src = _image_source(block)
                    if bbox is None or not src:
                        cells = []
                        break
                    width = max(bbox[2] - bbox[0], 0.0)
                    height = max(bbox[3] - bbox[1], 0.0)
                    # 色标/比例尺常是独立小条带；别把色标标签当成子图。
                    if height < 0.09 and height > 0 and width / height > 2.5:
                        continue
                    label_block = label_blocks.get((page.page_idx, block_index), block)
                    label = ""
                    for text in _caption_groups(label_block):
                        text = _label_caption_text(text, bilingual_labels)
                        if re.match(r"^[（(]\s*[a-zA-Z]\s*[)）]", text.strip()):
                            label = _label_plain(text)
                            break
                    fallback = ""
                    for text in _caption_groups(label_block):
                        text = _label_caption_text(text, bilingual_labels)
                        if re.match(r"^(?:Fig\.|Figure|图)", text, re.I):
                            continue
                        if len(text.split()) < 2 and not re.search(r"[\u4e00-\u9fff]", text):
                            continue
                        fallback = _label_plain(text)
                        break
                    cells.append({
                        "src": src,
                        "label": label,
                        "fallback": fallback,
                        "left": bbox[0],
                        "top": bbox[1],
                        "width": max(bbox[2] - bbox[0], 0.05),
                    })
                if not cells:
                    continue
                captions: dict[str, str] = {}
                for block_index, block in segment:
                    label_block = label_blocks.get((page.page_idx, block_index), block)
                    for text in _caption_groups(label_block):
                        text = _label_caption_text(text, bilingual_labels)
                        letter, suffix = _label_suffix(text)
                        if letter and suffix:
                            captions.setdefault(letter, suffix)
                html = _grid_html(cells, captions)
                first_index = min(block_pos for block_pos, _ in segment)
                last_index = max(block_pos for block_pos, _ in segment)
                group_key = f"{page.page_idx}:{first_index}:{last_index}"
                for block_index, _ in segment:
                    plan[(page.page_idx, block_index)] = {
                        "html": html if block_index == last_index else "",
                        "group": group_key,
                    }
            index = cursor

    # 图组外的无主图注视觉块（MinerU 常把底行/侧栏单独成块）：
    # 与已有组 bbox 重叠且没有主图注的，并回该组，避免裁剪漏掉半张图。
    for page in reference.pages:
        blocks = list(page.blocks or [])
        visual = {pos for pos, block in enumerate(blocks)
                  if getattr(block, "type", None) in {"image", "chart"}}
        groups: dict[str, list[int]] = {}
        for (page_idx, pos), entry in plan.items():
            if page_idx == page.page_idx:
                try:
                    _, first, last = entry["group"].split(":")
                    group = entry["group"]
                except (KeyError, ValueError):
                    continue
                groups.setdefault(group, []).extend(range(int(first), int(last) + 1))
        for group, members in list(groups.items()):
            members = sorted(set(pos for pos in members if pos in visual))
            if not members:
                continue
            known = members[:]
            changed = False
            for pos in sorted(visual - set(known)):
                block = blocks[pos]
                bbox = _bbox_of(block)
                if not bbox or _has_main_caption(block):
                    continue
                boxes = [_bbox_of(blocks[item]) for item in known]
                boxes = [box for box in boxes if box]
                if not boxes:
                    continue
                gx0 = min(box[0] for box in boxes)
                gy0 = min(box[1] for box in boxes)
                gx1 = max(box[2] for box in boxes)
                gy1 = max(box[3] for box in boxes)
                x_overlap = min(gx1, bbox[2]) - max(gx0, bbox[0])
                y_overlap = min(gy1, bbox[3]) - max(gy0, bbox[1])
                if x_overlap <= 0.03:
                    continue
                if y_overlap < -0.03:
                    continue
                known.append(pos)
                changed = True
            if not changed:
                continue
            new_group = f"{page.page_idx}:{min(known)}:{max(known)}"
            for (page_idx, pos), entry in list(plan.items()):
                if page_idx == page.page_idx and entry.get("group") == group:
                    entry["group"] = new_group
            for pos in sorted(set(known) - set(members)):
                plan[(page.page_idx, pos)] = {"html": "", "group": new_group}
    return plan


TAIL_WORDS = {"distance", "separation", "angle", "length", "coefficient"}


def load_glossary_variants(path) -> dict[str, list[str]]:
    """从用户目录读取 glossary_variants.json，不在代码里内置领域词。"""
    import json
    from pathlib import Path

    file = Path(path)
    if not file.is_file():
        return {}
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    result: dict[str, list[str]] = {}
    for term, values in data.items():
        if isinstance(term, str) and isinstance(values, list):
            cleaned = [str(value).strip() for value in values if str(value).strip()]
            if cleaned:
                result[term.strip().lower().replace("-", " ")] = cleaned
    return result


def _term_keys(term: str) -> list[str]:
    key = term.lower().replace("-", " ")
    keys = [key]
    words = key.split()
    if words and words[-1] in TAIL_WORDS and len(words) > 1:
        keys.append(" ".join(words[:-1]))
    return keys


def _term_in_source(term: str, source_norm: str) -> bool:
    for key in _term_keys(term):
        if re.search(rf"\b{re.escape(key)}(?:s|es)?\b", source_norm, re.I):
            return True
    return False


def _term_variants(term: str, variants: dict[str, list[str]] | None = None) -> list[str]:
    values: list[str] = []
    for key in _term_keys(term):
        values.extend((variants or {}).get(key, []))
    return list(dict.fromkeys(values))


def glossary_replacements(glossary: dict[str, str],
                          variants: dict[str, list[str]] | None = None) -> dict[str, str]:
    """术语表 + 用户提供的变体 → 规范译法。"""
    replacements: dict[str, str] = {}
    for term, canonical in glossary.items():
        for variant in _term_variants(term, variants):
            if variant and variant != canonical:
                replacements[variant] = canonical
    return replacements


def replace_terms_in_text(text: str, replacements: dict[str, str]) -> tuple[str, int]:
    changed = 0
    for variant in sorted(replacements, key=len, reverse=True):
        canonical = replacements[variant]
        if variant in text:
            text = text.replace(variant, canonical)
            changed += 1
    return text, changed


def enforce_glossary(mj, glossary: dict[str, str], reference=None,
                     variants: dict[str, list[str]] | None = None) -> int:
    """按术语表统一译文用词（纯字符串替换，不消耗模型 token）。"""
    ref_blocks = {}
    if reference is not None:
        ref_blocks = {(page.page_idx, index): block
                      for page in reference.pages for index, block in enumerate(page.blocks or [])}
    changed = 0
    for page_idx, index, block in iter_blocks(mj):
        if getattr(block, "type", None) not in {"text", "caption", "doc_title", "paragraph_title"}:
            continue
        spans = spans_of(block) or []
        ref = ref_blocks.get((page_idx, index))
        source, _ = build_source(spans_of(ref) or []) if ref is not None else build_source(spans)
        if not source:
            continue
        source_norm = source.replace("-", " ")
        for term, canonical in sorted(glossary.items(), key=lambda item: len(item[0]), reverse=True):
            if not canonical:
                continue
            if not _term_in_source(term, source_norm):
                continue
            for variant in _term_variants(term, variants):
                if variant == canonical:
                    continue
                for span in spans:
                    if getattr(span, "type", None) != "text":
                        continue
                    text = str(span.content)
                    if variant in text:
                        span.content = text.replace(variant, canonical)
                        changed += 1

    # 表格单元格不在 text span 里，单独对表格 HTML 做同样的替换
    replacements: dict[str, str] = {}
    for term, canonical in sorted(glossary.items(), key=lambda item: len(item[0]), reverse=True):
        for variant in _term_variants(term, variants):
            if variant != canonical:
                replacements[variant] = canonical
    if replacements:
        # 对全篇文本再做一次兜底：有些句子把术语简写，按原文匹配抓不到，
        # 但译文里的用户变体词本身已经足够明确。
        for _, _, block in iter_blocks(mj):
            if getattr(block, "type", None) not in {
                "text", "caption", "doc_title", "paragraph_title"
            }:
                continue
            for span in spans_of(block) or []:
                if getattr(span, "type", None) != "text":
                    continue
                text = str(span.content)
                new_text = text
                for variant in sorted(replacements, key=len, reverse=True):
                    canonical = replacements[variant]
                    if variant in new_text:
                        new_text = new_text.replace(variant, canonical)
                if new_text != text:
                    span.content = new_text
                    changed += 1

        for _, _, block in iter_blocks(mj):
            if getattr(block, "type", None) != "table":
                continue
            for item in block.content or []:
                text = getattr(item, "content", None)
                if not isinstance(text, str):
                    continue
                new_text = text
                for variant in sorted(replacements, key=len, reverse=True):
                    canonical = replacements[variant]
                    if variant in new_text:
                        new_text = new_text.replace(variant, canonical)
                if new_text != text:
                    item.content = new_text
                    changed += 1
    return changed


INSTITUTION_RE = re.compile(
    r"\b(?:Department|University|Institute|"
    r"Laboratory|School|Faculty|College|Academy|Center|Centre)\b|"
    r"\b(?:street|road)\b|P\.?O\.?\s*Box|\b\d{5}\b",
    re.I,
)


def fix_author_lines(mj, reference) -> int:
    """作者行必须保留原名；本地小模型会音译，这里按原文恢复。"""
    ref_blocks = {(page.page_idx, index): block
                  for page in reference.pages for index, block in enumerate(page.blocks or [])}
    fixed = 0
    for page_idx, index, block in iter_blocks(mj):
        if getattr(block, "type", None) != "text":
            continue
        ref = ref_blocks.get((page_idx, index))
        if ref is None:
            continue
        source, _ = build_source(spans_of(ref) or [])
        source = source.strip()
        if not (10 <= len(source) <= 400) or re.search(r"[.!?]", source):
            continue
        if INSTITUTION_RE.search(source):
            continue
        names = re.findall(r"\b[A-Z][a-z]+\s+[A-Z][a-z]+\b", source)
        if len(names) < 2 or not re.search(r"\d", source):
            continue
        spans = [sp for sp in (spans_of(block) or []) if getattr(sp, "type", None) == "text"]
        if not spans or not any(re.search(r"[\u4e00-\u9fff]", str(sp.content)) for sp in spans):
            continue
        block.content = rebuild_spans("作者：" + source)
        fixed += 1
    return fixed


REFERENCE_TITLES = {"references", "bibliography", "参考文献"}


def force_passthrough_translations(translations: dict[str, str], source_mj) -> int:
    """passthrough 单元永远用原文，旧译文/模型误翻都不生效。"""
    count = 0
    for unit in iter_units(source_mj):
        if is_passthrough_unit(unit.source, unit.kind):
            if translations.get(unit.uid) != unit.source:
                translations[unit.uid] = unit.source
                count += 1
    return count


def restore_reference_blocks(target, reference) -> int:
    """把标题之后的参考文献块恢复成原文，避免旧译文或误判 text 被翻译。"""
    ref_blocks = {
        (page.page_idx, index): block
        for page in reference.pages
        for index, block in enumerate(page.blocks or [])
    }
    restored = 0
    in_refs = False
    for page_idx, index, block in iter_blocks(target):
        src = ref_blocks.get((page_idx, index))
        if src is None:
            continue
        src_text, _ = build_source(spans_of(src) or [])
        target_text, _ = build_source(spans_of(block) or [])
        title = (src_text or target_text).strip().lower().rstrip(":：")
        if getattr(src, "type", None) in {"doc_title", "paragraph_title"} and title in REFERENCE_TITLES:
            in_refs = True
            continue
        if in_refs:
            if getattr(src, "type", None) in {"doc_title", "paragraph_title"}:
                in_refs = False
                continue
            block.content = src.content
            restored += 1
    return restored


def _table_prose_targets(markup: str) -> tuple[str, str, str]:
    """返回 (heading, prose, 去掉两类单元格后的 HTML)；没有则空。"""
    from html.parser import HTMLParser

    class Collector(HTMLParser):
        def __init__(self):
            super().__init__()
            self.cells: list[str] = []
            self._in = False
            self._buf: list[str] = []

        def handle_starttag(self, tag, attrs):
            if tag.lower() in {"td", "th"}:
                self._in = True
                self._buf = []

        def handle_endtag(self, tag):
            if tag.lower() in {"td", "th"} and self._in:
                self.cells.append(" ".join("".join(self._buf).split()))
                self._in = False

        def handle_data(self, data):
            if self._in:
                self._buf.append(data)

    collector = Collector()
    try:
        collector.feed(markup)
    except Exception:
        return "", "", markup
    heading = ""
    prose = ""
    for cell in collector.cells:
        if not heading and re.match(r"^\d+(?:\.\d+)*\.?\s+[A-Za-z]", cell):
            heading = cell
        if len(cell) >= 160 and len(cell.split()) >= 18:
            prose = cell
    if not heading or not prose:
        return "", "", markup

    import html as _html

    def strip_cell(match):
        attrs, inner = match.group(1), match.group(2)
        text = " ".join(re.sub(r"<[^>]+>", " ", _html.unescape(inner)).split())
        if text == heading or text == prose:
            return f"<td{attrs}></td>"
        return match.group(0)

    cleaned = re.sub(r"<td\b([^>]*)>(.*?)</td>", strip_cell, markup, flags=re.S | re.I)
    return heading, prose, cleaned


def _raw_caption_text(item: dict) -> str:
    parts = []
    for span in item.get("content", []) or []:
        if isinstance(span, dict) and span.get("content"):
            parts.append(str(span["content"]))
    return " ".join(" ".join(parts).split())


TR_RE = re.compile(r"<tr\b[^>]*>.*?</tr>", re.S | re.I)
TD_RE = re.compile(r"<td\b[^>]*>(.*?)</td>", re.S | re.I)
TAG_STRIP_RE = re.compile(r"<[^>]+>")


def _merge_grouped_header(markup: str) -> tuple[str, int]:
    """把被拆成多格的分组表头按重复列周期合并，补 colspan。"""
    rows = TR_RE.findall(markup)
    if len(rows) < 2:
        return markup, 0
    first = TD_RE.findall(rows[0])
    second = TD_RE.findall(rows[1])
    if len(first) < 5 or len(first) != len(second):
        return markup, 0
    if any("colspan" in row.lower() for row in first):
        return markup, 0
    tail = [re.sub(r"\s+", " ", TAG_STRIP_RE.sub("", cell)).strip() for cell in second[1:]]
    period = 0
    for width in range(2, len(tail) // 2 + 1):
        if len(tail) % width:
            continue
        if all(tail[i] == tail[i % width] for i in range(len(tail))):
            period = width
            break
    if not period or len(first) != 1 + period * (len(tail) // period):
        return markup, 0
    header = first[0]
    merged = [f'<td colspan="{period}">' + " ".join(
        cell.strip() for cell in first[1 + n * period:1 + (n + 1) * period]) + "</td>"
        for n in range(len(tail) // period)]
    new_row = "<tr><td>" + header + "</td>" + "".join(merged) + "</tr>"
    return markup.replace(rows[0], new_row, 1), 1


def merge_grouped_table_headers_file(path) -> int:
    """表头按重复列模式合并；写入 middle_json。"""
    import json
    from pathlib import Path

    file = Path(path)
    try:
        raw = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 0
    changed = 0
    for page in raw.get("pages", []) or []:
        for block in page.get("blocks", []) or []:
            if block.get("type") != "table":
                continue
            for item in block.get("content", []) or []:
                if item.get("type") != "table_body":
                    continue
                markup, count = _merge_grouped_header(str(item.get("content", "")))
                if count:
                    item["content"] = markup
                    changed += count
    if changed:
        file.write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
    return changed


def split_multi_main_captions_file(path) -> int:
    """一个视觉块挂了两幅主图注时，把前一幅移给上一张图。"""
    import json
    from pathlib import Path

    file = Path(path)
    try:
        raw = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 0
    moved = 0
    for page in raw.get("pages", []):
        blocks = page.get("blocks", [])
        for index, block in enumerate(blocks):
            if block.get("type") not in {"image", "chart"}:
                continue
            captions = [item for item in block.get("content", []) or []
                        if item.get("type") in {"image_caption", "chart_caption"}
                        and re.match(r"^(?:Fig\.|Figure|图)", _raw_caption_text(item), re.I)]
            if len(captions) < 2 or index == 0:
                continue
            prev = blocks[index - 1]
            if prev.get("type") not in {"image", "chart"}:
                continue
            for extra in captions[:-1]:
                block["content"].remove(extra)
                prev.setdefault("content", []).append(extra)
                moved += 1
    if moved:
        file.write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
    return moved


def repair_split_captions_file(path) -> int:
    """把被 PDF 行尾拆开的子图 caption 合成一个翻译单元。"""
    import json
    from pathlib import Path

    file = Path(path)
    try:
        raw = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 0
    repaired = 0
    for page in raw.get("pages", []):
        for block in page.get("blocks", []):
            if block.get("type") not in {"image", "chart"}:
                continue
            items = list(block.get("content", []) or [])
            index = 0
            while index < len(items) - 1:
                current = items[index]
                nxt = items[index + 1]
                if current.get("type") not in {"image_caption", "chart_caption"}:
                    index += 1
                    continue
                if nxt.get("type") not in {"image_caption", "chart_caption"}:
                    index += 1
                    continue
                text = _raw_caption_text(current)
                nxt_text = _raw_caption_text(nxt)
                if not re.match(r"^[（(]\s*[a-zA-Z]\s*[)）]", text):
                    index += 1
                    continue
                if re.match(r"^[（(]\s*[a-zA-Z]\s*[)）]", nxt_text) or re.match(r"^(?:Fig\.|Figure|图)", nxt_text, re.I):
                    index += 1
                    continue
                if re.fullmatch(r"[A-Z][A-Z0-9-]{1,7}", nxt_text):
                    index += 1
                    continue
                spans = list(current.get("content", []) or [])
                if text.rstrip().endswith("-"):
                    if spans and isinstance(spans[-1], dict):
                        spans[-1]["content"] = str(spans[-1].get("content", "")) + nxt_text
                    else:
                        spans.append({"type": "text", "content": nxt_text})
                else:
                    spans.append({"type": "text", "content": " "})
                    spans.extend(nxt.get("content", []) or [])
                current["content"] = spans
                items.pop(index + 1)
                repaired += 1
            block["content"] = items
    if repaired:
        file.write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
    return repaired


def repair_table_prose_file(path) -> int:
    """prepare 阶段的保守修复：把 table 吞掉的标题/正文拆成普通块。"""
    import json
    from pathlib import Path

    file = Path(path)
    try:
        raw = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 0
    repaired = 0
    for page in raw.get("pages", []):
        blocks = page.get("blocks", [])
        for block in list(blocks):
            if block.get("type") != "table":
                continue
            body = next((item for item in block.get("content", [])
                         if item.get("type") == "table_body"), None)
            if body is None:
                continue
            heading, prose, cleaned = _table_prose_targets(str(body.get("content", "")))
            if not heading or not prose:
                continue
            body["content"] = cleaned
            insert_at = len(blocks)
            for pos, item in enumerate(blocks):
                if item.get("type") in {"page_footnote", "footer", "page_number"}:
                    insert_at = pos
                    break
            indices = [int(item.get("index", 0)) for item in blocks if isinstance(item.get("index"), int)]
            next_index = max(indices, default=0) + 1
            bbox = block.get("bbox") or [0.1, 0.1, 0.9, 0.9]
            new_blocks = [
                {
                    "type": "paragraph_title", "index": next_index, "bbox": bbox,
                    "content": [{"type": "text", "content": heading}],
                    "level": 2,
                },
                {
                    "type": "text", "index": next_index + 1, "bbox": bbox,
                    "content": [{"type": "text", "content": prose}],
                },
            ]
            blocks[insert_at:insert_at] = new_blocks
            body_types = {"image": "image_body", "table": "table_body",
                          "chart": "chart_body"}
            for block_index, item in enumerate(blocks):
                item["index"] = block_index
                body_type = body_types.get(item.get("type"))
                if not body_type:
                    continue
                for child in item.get("content", []) or []:
                    if child.get("type") == body_type:
                        child["index"] = block_index
                        if item.get("bbox") is not None:
                            child["bbox"] = item["bbox"]
            repaired += 1
            break
    if repaired:
        file.write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
    return repaired


def tidy_punctuation(mj) -> int:
    """中文之间多余的空格连字符：`旋翼 - 机体` → `旋翼-机体`。"""
    changed = 0
    pattern = re.compile(r"(?<=[\u4e00-\u9fff])\s*-\s*(?=[\u4e00-\u9fff])")
    for _, _, block in iter_blocks(mj):
        for span in spans_of(block) or []:
            if getattr(span, "type", None) != "text":
                continue
            text = str(span.content)
            new = pattern.sub("-", text)
            if new != text:
                span.content = new
                changed += 1
    return changed


def relocate_main_captions(mj) -> int:
    """把「图注挂在下一组第一张子图上」的错位修回来。

    MinerU 有时把 Figure N 的整图图注挂到 Figure N+1 的第一张子图上：
    该块同时有长图注和 `(a)` 短标签，且后面还跟着同组子图。
    这种图注属于上一组，移到上一组最后一张图上，渲染时就会出现在表格下方。
    """
    moved = 0
    for page in mj.pages:
        blocks = list(page.blocks or [])
        for index, block in enumerate(blocks):
            if getattr(block, "type", None) not in {"image", "chart"}:
                continue
            items = list(getattr(block, "content", None) or [])
            mains = []
            for item in items:
                if getattr(item, "type", None) not in {"image_caption", "chart_caption"}:
                    continue
                text, _ = build_source(spans_of(item) or [])
                text = text.strip()
                if text and not _is_subfigure_caption(item) and len(text) > 8:
                    mains.append(item)
            if not mains or index + 1 >= len(blocks):
                continue
            nxt = blocks[index + 1]
            if getattr(nxt, "type", None) not in {"image", "chart"}:
                continue
            next_caps = [it for it in (nxt.content or [])
                         if getattr(it, "type", None) in {"image_caption", "chart_caption"}
                         and _is_subfigure_caption(it)]
            if not next_caps:
                continue
            prev = blocks[index - 1] if index > 0 else None
            if prev is None or getattr(prev, "type", None) not in {"image", "chart"}:
                continue
            # ChartAnnotationBlock 不能塞进 ImageBlock，只有同类块才能互相搬运图注
            if getattr(prev, "type", None) != getattr(block, "type", None):
                continue
            for item in mains:
                items.remove(item)
                prev.content = list(prev.content or []) + [item]
                moved += 1
            block.content = items
    return moved


def prepare_image_layout(mj, *, reference=None, label_reference=None,
                         bilingual_labels: bool = False, enabled: bool = True,
                         crop_map: dict[str, Any] | None = None):
    """把原文识别出的多子图组套到目标模型上；返回 (renderer, 统计)。

    两处坑：
      1. `render()` 内部会重建 block 对象，按 id() 映射会失效 —— 用图片路径做键；
      2. 译文可能把子图注 (a) 写成「子图（a）」，所以短图注一律视为子图注。
    """
    renderer = make_image_renderer()
    stats = {"groups": 0, "cells": 0}
    if not enabled:
        return renderer, stats

    plan = detect_figure_grids(
        reference if reference is not None else mj,
        label_reference=label_reference, bilingual_labels=bilingual_labels)
    if not plan:
        return renderer, stats

    if crop_map:
        for entry in plan.values():
            if not entry.get("html"):
                continue
            spec = crop_map.get(entry.get("group"))
            if not spec:
                continue
            src = spec.get("crop") if isinstance(spec, dict) else str(spec)
            if not src:
                continue
            entry["html"] = (
                '<div style="text-align:center">'
                f'<img src="{src}" style="width:100%;max-width:min(100%,900px);'
                'height:auto;object-fit:contain" alt=""></div>'
            )

    if crop_map:
        crop_by_source: dict[str, tuple[str, dict]] = {}
        for group, spec in crop_map.items():
            if not isinstance(spec, dict):
                continue
            for src in spec.get("sources", []) or []:
                crop_by_source[str(src)] = (str(group), spec)
        crop_targets: dict[str, list[tuple[int, int]]] = {}
        for page_idx, block_index, block in iter_blocks(mj):
            if getattr(block, "type", None) not in {"image", "chart"}:
                continue
            src = _image_source(block)
            if src not in crop_by_source:
                continue
            group, _spec = crop_by_source[src]
            plan[(page_idx, block_index)] = {"html": "", "group": group}
            crop_targets.setdefault(group, []).append((page_idx, block_index))
        for group, positions in crop_targets.items():
            spec = crop_map.get(group, {})
            src = spec.get("crop") if isinstance(spec, dict) else str(spec)
            if not src:
                continue
            last = max(positions)
            plan[last]["html"] = (
                '<div style="text-align:center">'
                f'<img src="{src}" style="width:100%;max-width:min(100%,900px);'
                'height:auto;object-fit:contain" alt=""></div>'
            )

    by_source: dict[str, str] = {}
    for page_idx, block_index, block in iter_blocks(mj):
        entry = plan.get((page_idx, block_index))
        if entry is None:
            continue
        source = _image_source(block)
        if source:
            by_source[source] = entry["html"]
            stats["cells"] += 1

        # 组内非末尾 cell（包括色标小图）只负责占位，所有 caption 都不该单独渲染。
        if not entry.get("html"):
            block.content = [
                item for item in (block.content or [])
                if getattr(item, "type", None) not in {"image_caption", "chart_caption"}
            ]
            continue

        kept = []
        for item in block.content or []:
            if getattr(item, "type", None) not in {"image_caption", "chart_caption"}:
                kept.append(item)
                continue
            text, _ = build_source(spans_of(item) or [])
            label = text.strip()
            if _is_subfigure_caption(item) or _looks_like_subfigure(label) or len(label) <= 8:
                continue
            kept.append(item)
        block.content = kept

    stats["groups"] = len({entry["html"] for entry in plan.values() if entry["html"]})

    def grid_renderer(block: Any) -> str:
        source = _image_source(block)
        html = by_source.get(source)
        if html is not None:
            return html
        return renderer(block)

    return grid_renderer, stats


def paper_metadata_lines(mj, *, bilingual: bool = False) -> list[str]:
    """从 MinerU metadata 取期刊/DOI，补回被页眉去重清掉的刊物信息。"""
    metadata = getattr(mj, "metadata", None)
    document = getattr(metadata, "document", None)
    if document is None:
        return []
    subject = str(getattr(document, "subject", "") or "").strip()
    description = str(getattr(document, "description", "") or "").strip()
    text = subject or description
    if not text:
        return []
    text = re.sub(r"\s+", " ", text).strip()
    doi = ""
    match = re.search(r"doi:\s*(\S+)", text, re.I)
    if match:
        doi = match.group(1).rstrip(".;")
        text = text[:match.start()].rstrip(" .;")
    journal = text
    if not journal:
        return []
    label = "期刊 / Journal" if bilingual else "期刊"
    lines = [f"**{label}：** {journal}"]
    if doi:
        lines.append(f"**DOI：** {doi}")
    return lines


def render_markdown(mj, *, image_renderer=None) -> str:
    """用 MinerU 官方渲染器出 markdown（禁止自己拼字符串）。"""
    from mineru.render import MarkdownRenderOptions, RenderFormat, render

    options = MarkdownRenderOptions(image_renderer=image_renderer) if image_renderer else None
    return render(mj, RenderFormat.MARKDOWN, options=options) if options else render(mj, RenderFormat.MARKDOWN)


# ---------------------------------------------------------------- 结构遍历


def block_id(page_idx: int, block_index: int) -> str:
    return f"p{page_idx}b{block_index}"


def iter_blocks(mj) -> Iterator[tuple[int, int, Any]]:
    for page in mj.pages:
        for index, block in enumerate(page.blocks or []):
            yield page.page_idx, index, block


def _text_of(content: Any) -> str:
    return content if isinstance(content, str) else ""


def spans_of(item: Any) -> list[Any] | None:
    """取「行内条目列表」型 content；不是这种结构就返回 None。"""
    value = getattr(item, "content", None)
    return value if isinstance(value, list) else None


def caption_items(block: Any) -> list[Any]:
    """图片/表格/图表块里的 caption 子块。"""
    return [
        item
        for item in (block.content or [])
        if getattr(item, "type", None) in CAPTION_ITEM_TYPES
    ]


def table_body_item(block: Any) -> Any | None:
    for item in block.content or []:
        if getattr(item, "type", None) == "table_body":
            return item
    return None


# ---------------------------------------------------------------- 原文拼装


def collapse_spaces(text: str) -> str:
    """PDF 抽出来的换行/多空格在中文里没有意义，统一压成单空格。"""
    text = text.replace("\u00ad", "")
    return re.sub(r"[ \t\r\n]+", " ", text).strip()


def span_groups(spans: list[Any]) -> list[tuple[int, int]]:
    """把行内条目切成「连续可翻译段」，返回 [start, end) 列表。"""
    groups: list[tuple[int, int]] = []
    start: int | None = None
    for index, span in enumerate(spans):
        translatable = getattr(span, "type", None) in TRANSLATABLE_SPAN_TYPES
        if translatable and start is None:
            start = index
        elif not translatable and start is not None:
            groups.append((start, index))
            start = None
    if start is not None:
        groups.append((start, len(spans)))
    return groups


_NO_SPACE_BEFORE = set("，。、；：！？）】》’”%,.;:!?)]}")
_NO_SPACE_AFTER = set("（【《‘“([{")


def _is_cjk(ch: str) -> bool:
    return "\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f" or "\uff00" <= ch <= "\uffef"


def _needs_space(left: str, right: str) -> bool:
    """两段文字直接拼接时是否要补空格。

    MinerU 的行内条目通常不带首尾空格，直接 "".join 会把
    `where` + `$V(t)$` + `is` 粘成 `where$V(t)$is`：
    英文读不了，而且有些 Markdown 数学扩展会因为 `$` 紧贴字母而解析失败。
    """
    if not left or not right:
        return False
    if left[-1].isspace() or right[0].isspace():
        return False
    if _is_cjk(left[-1]) or _is_cjk(right[0]):
        return False
    if left[-1] in _NO_SPACE_AFTER or right[0] in _NO_SPACE_BEFORE:
        return False
    return True


def _join_spans(parts: list[str]) -> str:
    out = ""
    for part in parts:
        if not part:
            continue
        if out and _needs_space(out, part):
            out += " "
        out += part
    return out


def build_source(spans: list[Any]) -> tuple[str, list[str]]:
    """把一段行内条目拼成「带 $公式$ 的纯文本」，并返回公式清单。"""
    parts: list[str] = []
    formulas: list[str] = []
    for span in spans:
        kind = getattr(span, "type", None)
        content = _text_of(getattr(span, "content", ""))
        if kind == "text":
            parts.append(content)
        elif kind == "equation_inline":
            latex = content.strip()
            formulas.append(latex)
            parts.append(f"${latex}$")
    return collapse_spaces(_join_spans(parts)), formulas


def split_formulas(text: str) -> list[str]:
    """从译文里按 $...$ 抽出公式（用于校验与回填）。"""
    return [m.group(1).strip() for m in re.finditer(r"\$([^$]+)\$", text)]


# ---------------------------------------------------------------- 译文回填


def make_span(kind: str, content: str):
    """构造行内条目对象；依赖 docvortex 的 schema 类。"""
    from docvortex.schema import EquationInlineSpan, TextSpan

    if kind == "equation_inline":
        return EquationInlineSpan(type="equation_inline", content=content)
    return TextSpan(type="text", content=content)


def rebuild_spans(zh_text: str) -> list[Any]:
    """把带 $公式$ 的译文重新拆成 text / equation_inline 条目。

    两个坑（都是实测踩到的）：
      1. 原文是 `$A$ $B$` 时，中间的纯空格 span 如果被 strip 掉，渲染后就粘成
         `$A$$B$`，会被当成行间公式，QA 误报「公式数量不一致」；
      2. 相邻两个公式之间没有文字时，渲染器同样会粘连。
    所以：空白 span 保留成一个空格，相邻公式之间补一个空格。
    """
    spans: list[Any] = []
    cursor = 0

    def text_span(raw: str) -> Any:
        """保留与公式相邻的那一个空格。

        英文段落里 `where $V(t)$ is` 的空格一旦被 strip 掉，
        渲染出来就是 `where$V(t)$is`：英文粘成一坨，
        部分 Markdown 数学扩展还会因为 `$` 紧贴字母而放弃解析。
        """
        if not raw.strip():
            return make_span("text", " ")
        lead = " " if raw[0].isspace() and spans else ""
        trail = " " if raw[-1].isspace() else ""
        return make_span("text", f"{lead}{raw.strip()}{trail}")

    for match in re.finditer(r"\$([^$]+)\$", zh_text):
        gap = zh_text[cursor:match.start()]
        if gap:
            spans.append(text_span(gap))
        spans.append(make_span("equation_inline", match.group(1).strip()))
        cursor = match.end()
    tail = zh_text[cursor:]
    if tail.strip():
        spans.append(text_span(tail))

    # 相邻公式之间补空格，避免被渲染成 $$ 粘连
    spaced: list[Any] = []
    for span in spans:
        if (spaced
                and getattr(spaced[-1], "type", None) == "equation_inline"
                and getattr(span, "type", None) == "equation_inline"):
            spaced.append(make_span("text", " "))
        spaced.append(span)
    return spaced


def rebuild_from_groups(spans: list[Any], groups: list[tuple[int, int]],
                        translations: dict[int, str], *, bilingual: bool = False) -> list[Any]:
    """按分组把译文写回条目列表；未翻译的组保留原文。"""
    out: list[Any] = []
    cursor = 0
    for group_index, (start, end) in enumerate(groups):
        out.extend(spans[cursor:start])
        zh = translations.get(group_index)
        if zh is None:
            out.extend(spans[start:end])
        else:
            if bilingual:
                english, _ = build_source(spans[start:end])
                zh = f"{english}\n\n{zh}"
            out.extend(rebuild_spans(zh))
        cursor = end
    out.extend(spans[cursor:])
    return out


def replace_table_cells_bilingual(markup: str,
                                   translations: dict[int, str]) -> str:
    """双语表格按单元格合并：English<br>中文，避免按 text node 交错。"""
    parts = TAG_RE.split(markup)
    out: list[str] = []
    index = 0
    cell_open = re.compile(r"^<(?:td|th)\b", re.I)
    cell_close = re.compile(r"^</(?:td|th)>", re.I)
    while index < len(parts):
        part = parts[index]
        if index % 2 == 1 and cell_open.match(part):
            opening = part
            source_inner: list[str] = []
            chinese_inner: list[str] = []
            translated = False
            index += 1
            while index < len(parts):
                current = parts[index]
                if index % 2 == 1 and cell_close.match(current):
                    closing = current
                    index += 1
                    break
                source_inner.append(current)
                if index % 2 == 0 and index in translations:
                    chinese_inner.append(html.escape(translations[index]))
                    translated = True
                else:
                    chinese_inner.append(current)
                index += 1
            else:
                closing = ""
            if translated:
                out.append(opening + "".join(source_inner) + "<br>"
                           + "".join(chinese_inner) + closing)
            else:
                out.append(opening + "".join(source_inner) + closing)
            continue
        out.append(part)
        index += 1
    return "".join(out)


# ---------------------------------------------------------------- 表格 HTML


TAG_RE = re.compile(r"(<[^>]+>)")
LATEXISH_RE = re.compile(r"[\\^_{}]")


def html_units(markup: str) -> list[tuple[int, str]]:
    """返回 (文本节点下标, 文本)；空白、纯数字、无英文、<eq> 里的公式都跳过。

    表格里会出现 `<td><eq>d_{model}</eq></td>` 这种带公式的单元格，
    公式文本绝不能送去翻译，否则一翻就坏。
    """
    parts = TAG_RE.split(markup)
    out: list[tuple[int, str]] = []
    inside_eq = 0
    for index, part in enumerate(parts):
        if index % 2 == 1:  # 标签
            tag = part.lower()
            if tag.startswith("<eq"):
                inside_eq += 1
            elif tag.startswith("</eq"):
                inside_eq = max(0, inside_eq - 1)
            continue
        if inside_eq:
            continue
        text = collapse_spaces(html.unescape(part))
        if not text or not re.search(r"[A-Za-z]{2,}", text):
            continue
        if LATEXISH_RE.search(text):  # 看起来是公式残片，别碰
            continue
        out.append((index, text))
    return out


def html_eq_fragments(markup: str) -> list[str]:
    """表格里 <eq>…</eq> 的公式清单，QA 用它证明单元格公式没被改。"""
    return [re.sub(r"\s+", "", item) for item in re.findall(r"<eq>(.*?)</eq>", markup, re.S)]


def replace_html_text(markup: str, replacements: dict[int, str],
                      *, bilingual: bool = False) -> str:
    """按节点下标替换文本节点，标签原样保留。"""
    parts = TAG_RE.split(markup)
    for index, value in replacements.items():
        if index < len(parts) and index % 2 == 0:
            escaped = html.escape(value)
            if bilingual:
                escaped = escaped.replace("\n\n", "<br>")
            parts[index] = escaped
    return "".join(parts)


def html_scaffold(markup: str) -> str:
    """标签骨架指纹：QA 用它证明表格结构没被改。"""
    return "".join(part for index, part in enumerate(TAG_RE.split(markup)) if index % 2 == 1)


# ---------------------------------------------------------------- 单元枚举


def _group_uid(base: str, group_index: int, total_groups: int, whole_block: bool) -> str:
    if whole_block and total_groups == 1:
        return base
    return f"{base}#r{group_index}"


def units_for_spans(base: str, page: int, block_type: str, kind: str,
                    spans: list[Any]) -> list[Unit]:
    groups = span_groups(spans)
    units: list[Unit] = []
    for group_index, (start, end) in enumerate(groups):
        source, formulas = build_source(spans[start:end])
        if not source:
            continue
        uid = _group_uid(base, group_index, len(groups), whole_block=True)
        units.append(Unit(uid, page, block_type, kind, source, formulas, len(source),
                          group_index, start, end))
    return units


def running_header_keys(mj) -> set[tuple[int, int]]:
    """找出「每页都重复、位于页面顶/底部的短文本」——被 MinerU 误判成 text 的页眉页脚。

    实测：`Accepted Version of:` 这类行在 37 页里出现 27 次、全被当正文翻译，
    白烧 token 还污染译文。
    """
    seen: dict[str, list[tuple[int, int]]] = {}
    for page in mj.pages:
        for index, block in enumerate(page.blocks or []):
            if getattr(block, "type", None) not in {"text", "header", "footer"}:
                continue
            spans = spans_of(block)
            if not spans:
                continue
            text, _ = build_source(spans)
            if not (6 <= len(text) <= 120):
                continue
            bbox = getattr(block, "bbox", None)
            if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
                continue
            try:
                top, bottom = float(bbox[1]), float(bbox[3])
            except (TypeError, ValueError):
                continue
            if top < 0.08 or bottom > 0.92:
                seen.setdefault(text.lower(), []).append((page.page_idx, index))

    keys: set[tuple[int, int]] = set()
    for occurrences in seen.values():
        pages = {page for page, _ in occurrences}
        if len(pages) >= 3:
            keys.update(occurrences)
    return keys


def clear_blocks(mj, keys: set[tuple[int, int]]) -> int:
    """按 (页号, 块序号) 清空内容；用于把重复页眉从成品里去掉。"""
    removed = 0
    for page_idx, index, block in iter_blocks(mj):
        if (page_idx, index) in keys and getattr(block, "content", None):
            block.content = []
            removed += 1
    return removed


def drop_running_headers(mj) -> int:
    """把识别出的重复页眉/页脚清空，避免它们在成品里重复出现。"""
    keys = running_header_keys(mj)
    removed = 0
    for page_idx, index, block in iter_blocks(mj):
        if (page_idx, index) in keys and getattr(block, "content", None):
            block.content = []
            removed += 1
    return removed


TERMINAL_RE = re.compile(r"[.!?。！？；;:：]\s*$")


def _mark_continuations(units: list[Unit]) -> None:
    """标记「上一段没说完、下一段接着说」的段落。

    实测：分页处常把一句话切成两段，翻译时如果不提示，
    agent 会把两半当成两个独立段落翻，读起来断裂。
    """
    # 图注、表头、表注、脚注会插在句子中间；判断续句时必须跳过去。
    SKIP_KINDS = {"caption", "table_cell", "footnote"}
    for index, unit in enumerate(units[:-1]):
        if unit.kind != "paragraph":
            continue
        if TERMINAL_RE.search(unit.source):
            continue
        j = index + 1
        while j < len(units) and units[j].kind in SKIP_KINDS:
            j += 1
        if j >= len(units):
            continue
        nxt = units[j]
        if nxt.kind != "paragraph":
            continue
        if not re.match(r"[a-z]", nxt.source):
            continue
        unit.continues_next = True
        nxt.continues_prev = True
        if re.search(r"[A-Za-z]-$", unit.source.strip()):
            unit.word_break = True
            nxt.word_break_prev = True


def iter_units(mj) -> Iterator[Unit]:
    """按固定顺序枚举所有需要翻译的单元（seg 与 merge 必须结果一致）。"""
    units = list(_iter_units_raw(mj))
    _mark_continuations(units)
    yield from units


def _iter_units_raw(mj) -> Iterator[Unit]:
    skip_keys = running_header_keys(mj)
    for page_idx, block_index, block in iter_blocks(mj):
        block_type = getattr(block, "type", None)
        if block_type in SKIP_BLOCK_TYPES or (page_idx, block_index) in skip_keys:
            continue
        base = block_id(page_idx, block_index)

        if block_type in TRANSLATABLE_BLOCK_TYPES:
            spans = spans_of(block)
            if spans:
                yield from units_for_spans(base, page_idx, block_type,
                                            TRANSLATABLE_BLOCK_TYPES[block_type], spans)
            continue

        if block_type in NESTED_TEXT_BLOCK_TYPES:
            for child_index, child in enumerate(block.content or []):
                spans = spans_of(child)
                if not spans:
                    continue
                yield from units_for_spans(f"{base}#i{child_index}", page_idx, block_type,
                                            NESTED_TEXT_BLOCK_TYPES[block_type], spans)
            continue

        if block_type in VISUAL_BLOCK_TYPES:
            for caption_index, caption in enumerate(caption_items(block)):
                spans = spans_of(caption)
                if not spans:
                    continue
                yield from units_for_spans(f"{base}#c{caption_index}", page_idx,
                                            block_type, "caption", spans)

            if block_type == "table":
                body = table_body_item(block)
                markup = _text_of(getattr(body, "content", "")) if body is not None else ""
                for node_index, text in html_units(markup):
                    yield Unit(f"{base}#t{node_index}", page_idx, block_type,
                               "table_cell", text, [], len(text))


def unit_map(mj) -> dict[str, Unit]:
    return {unit.uid: unit for unit in iter_units(mj)}


# ---------------------------------------------------------------- 回填整篇


def _apply_spans(base: str, spans: list[Any], translations: dict[str, str],
                 bilingual: bool) -> list[Any]:
    groups = span_groups(spans)
    mapping: dict[int, str] = {}
    for group_index in range(len(groups)):
        uid = _group_uid(base, group_index, len(groups), whole_block=True)
        zh = translations.get(uid)
        if zh:
            mapping[group_index] = zh
    if not mapping:
        return spans
    return rebuild_from_groups(spans, groups, mapping, bilingual=bilingual)


def _apply_footnote(block, base: str, translations: dict[str, str],
                    bilingual: bool) -> list[str]:
    """脚注按整块合并：英文一行、中文一行，不按 hyperlink 分组交错。"""
    spans = spans_of(block)
    if not spans:
        return []
    groups = span_groups(spans)
    missing: list[str] = []
    zh_spans: list[Any] = []
    cursor = 0
    for group_index, (start, end) in enumerate(groups):
        uid = _group_uid(base, group_index, len(groups), whole_block=True)
        zh_spans.extend(spans[cursor:start])
        zh = translations.get(uid)
        if zh:
            zh_spans.extend(rebuild_spans(zh))
        else:
            zh_spans.extend(spans[start:end])
            if build_source(spans[start:end])[0]:
                missing.append(uid)
        cursor = end
    zh_spans.extend(spans[cursor:])
    if bilingual:
        block.content = list(spans) + [make_span("text", "\n\n")] + zh_spans
    else:
        block.content = zh_spans
    return missing


def apply_translations(mj, translations: dict[str, str], *, bilingual: bool = False) -> list[str]:
    """把译文写回中间表示；返回「有原文但没译文」的单元编号。"""
    for unit_id, value in list(translations.items()):
        normalized = normalize_private_use_symbols(value)
        if normalized != value:
            translations[unit_id] = normalized
    missing: list[str] = []
    for page_idx, block_index, block in iter_blocks(mj):
        block_type = getattr(block, "type", None)
        base = block_id(page_idx, block_index)

        if block_type == "page_footnote":
            missing.extend(_apply_footnote(block, base, translations, bilingual))
            continue

        if block_type in TRANSLATABLE_BLOCK_TYPES:
            spans = spans_of(block)
            if not spans:
                continue
            block.content = _apply_spans(base, spans, translations, bilingual)
            for group_index, (start, end) in enumerate(span_groups(spans)):
                uid = _group_uid(base, group_index, len(span_groups(spans)), whole_block=True)
                if build_source(spans[start:end])[0] and uid not in translations:
                    missing.append(uid)
            continue

        if block_type in NESTED_TEXT_BLOCK_TYPES:
            for child_index, child in enumerate(block.content or []):
                spans = spans_of(child)
                if not spans:
                    continue
                child.content = _apply_spans(f"{base}#i{child_index}", spans, translations, bilingual)
                for group_index, (start, end) in enumerate(span_groups(spans)):
                    uid = _group_uid(f"{base}#i{child_index}", group_index,
                                     len(span_groups(spans)), whole_block=True)
                    if build_source(spans[start:end])[0] and uid not in translations:
                        missing.append(uid)
            continue

        if block_type in VISUAL_BLOCK_TYPES:
            for caption_index, caption in enumerate(caption_items(block)):
                spans = spans_of(caption)
                if not spans:
                    continue
                caption.content = _apply_spans(f"{base}#c{caption_index}", spans,
                                                translations, bilingual)
                for group_index, (start, end) in enumerate(span_groups(spans)):
                    uid = _group_uid(f"{base}#c{caption_index}", group_index,
                                     len(span_groups(spans)), whole_block=True)
                    if build_source(spans[start:end])[0] and uid not in translations:
                        missing.append(uid)

            if block_type == "table":
                body = table_body_item(block)
                markup = _text_of(getattr(body, "content", "")) if body is not None else ""
                if not markup:
                    continue
                replacements: dict[int, str] = {}
                for node_index, source_text in html_units(markup):
                    uid = f"{base}#t{node_index}"
                    zh = translations.get(uid)
                    if zh:
                        replacements[node_index] = zh
                    else:
                        missing.append(uid)
                if replacements:
                    if bilingual:
                        body.content = replace_table_cells_bilingual(
                            markup, replacements)
                    else:
                        body.content = replace_html_text(markup, replacements)
    return missing


# ---------------------------------------------------------------- 杂项


def sha256_text(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def count_latin(text: str) -> int:
    return sum(1 for ch in text if "a" <= ch.lower() <= "z")
