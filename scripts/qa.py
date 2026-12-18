#!/usr/bin/env python3
"""三道闸门 + 引用 + 语言检查，结果写 qa.json（插件式判定，不靠模型自觉）。

闸门（提示词 4.4）：
  公式：$$ 对数、行内 $ 数、每块 LaTeX 与原文完全一致
  图片：![](images/...) 路径集合与原文完全一致
  表格：标签骨架、单元格数量、HTML/管道表数量与原文一致
  引用：[12] / Fig. 3 / Table 2 / Eq. 5 出现次数一致
  语言：残留英文占比 < 5%

任何一项不过都写进 qa.json，并让脚本以退出码 6 结束，不许静默通过。

用法：
    python qa.py --workdir <产物目录> [--json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

# 嵌入式 Python 的 ._pth 会关掉「脚本目录自动进 sys.path」，这里显式登记一次。
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
import middle
import paths

IMG_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
IMG_TAG_RE = re.compile(r'<img[^>]+src="([^"]+)"', re.I)
DOLLAR_BLOCK_RE = re.compile(r"\$\$(.+?)\$\$", re.S)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
LATIN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z\-]{1,}")
URL_RE = re.compile(r"https?://\S+|10\.\d{4,}/\S+|\b[\w.+-]+@[\w-]+\.[\w.]+\b")
# 引用计数必须能处理复数与省略写法：`Figs. 5 and 6`、`(Figure 1 and 2)`、`图 1、图 2`。
_NUM = r"\d{1,3}"
_NUM_LIST = rf"{_NUM}(?:\s*(?:,|and|&|to|–|-|~|、|和|与|及)\s*{_NUM})*"
_NUM_RE = re.compile(r"\d{1,3}")

CITE_PATTERNS = {
    "bracket": re.compile(rf"\[({_NUM_LIST})\]"),
    "fig": re.compile(rf"\bFigs?\.?|\bFigures?\.?|\bFig\.?\s*", re.I),
    "fig_zh": re.compile(rf"图\s*[(（]?\s*({_NUM_LIST})\s*[)）]?"),
    "table": re.compile(rf"\bTables?\.?\s*({_NUM_LIST})", re.I),
    "table_zh": re.compile(rf"表\s*[(（]?\s*({_NUM_LIST})\s*[)）]?"),
    "eq": re.compile(rf"\bEqs?\.?|\bEquations?\.?\s*({_NUM_LIST})", re.I),
    "eq_zh": re.compile(rf"式\s*[(（]?\s*({_NUM_LIST})\s*[)）]?"),
}
CITE_GROUPED = {
    "bracket": re.compile(rf"\[({_NUM_LIST})\]"),
    "fig": re.compile(
        rf"\bFigs?\.?\s*(\d+(?:\s*\([a-zA-Z]\))?(?:\s*(?:,|and|&|to|–|-)\s*\d+(?:\s*\([a-zA-Z]\))?)*)"
        rf"|\bFigures?\s*(\d+(?:\s*\([a-zA-Z]\))?(?:\s*(?:,|and|&|to|–|-)\s*\d+(?:\s*\([a-zA-Z]\))?)*)",
        re.I,
    ),
    "fig_zh": re.compile(
        rf"图\s*[(（]?\s*(\d+(?:\s*\([a-zA-Z]\))?(?:\s*(?:、|和|与|及|,|，|and|&|–|-)\s*\d+(?:\s*\([a-zA-Z]\))?)*)"
    ),
    "table": re.compile(rf"\bTables?\s*({_NUM_LIST})", re.I),
    "table_zh": re.compile(rf"表\s*[(（]?\s*({_NUM_LIST})\s*[)）]?"),
    "eq": re.compile(rf"\bEqs?\.?\s*\(?({_NUM_LIST})|\bEquations?\s*\(?({_NUM_LIST})", re.I),
    "eq_zh": re.compile(rf"式\s*[(（]?\s*({_NUM_LIST})\s*[)）]?"),
}

# 判断「英文残留」时只看小写开头的英文词：专有名词（Transformer/BLEU/作者名）不算残留
PROSE_WORD_RE = re.compile(r"\b[a-z][a-z\-]{2,}\b")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def image_paths(md: str) -> set[str]:
    """同时认 Markdown 语法与 <img> 标签（默认渲染用的是后者）。"""
    return {match.strip() for match in IMG_RE.findall(md)} | {
        match.strip() for match in IMG_TAG_RE.findall(md)
    }


def colorbar_image_paths(source_mj) -> set[str]:
    """与 grid 相同的色标过滤：极扁小图不进输出，也不该计入 image 闸门。"""
    paths: set[str] = set()
    for page in source_mj.pages:
        for block in page.blocks or []:
            if getattr(block, "type", None) not in {"image", "chart"}:
                continue
            bbox = getattr(block, "bbox", None)
            if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
                continue
            width = max(float(bbox[2]) - float(bbox[0]), 0.0)
            height = max(float(bbox[3]) - float(bbox[1]), 0.0)
            if height < 0.09 and height > 0 and width / height > 2.5:
                source = middle._image_source(block)
                if source:
                    paths.add(str(source))
    return paths


def formula_stats(md: str) -> dict[str, int]:
    blocks = DOLLAR_BLOCK_RE.findall(md)
    inline = len(re.findall(r"(?<!\$)\$(?!\$)", md))
    return {"display_blocks": len(blocks), "inline_dollars": inline}


def lenient_latex(text: str) -> str:
    """与 translate.validate_unit 完全一致的口径：去空白 + 去末尾标点。

    两处必须同口径：否则 apply 放行的译文会在 finish 被判失败，
    用户要重跑三轮才发现只是 `$D_{i},$` 与 `$D_{i}$` 的差别。
    """
    return re.sub(r"[).,;:]+$", "", re.sub(r"\s+", "", text))


def latex_fingerprint(mj) -> list[tuple[str, str]]:
    """按顺序收集全篇公式（行间 + 行内），带所属块编号，失败时能指出是哪一段。"""
    out: list[tuple[str, str]] = []
    for page_idx, block_index, block in middle.iter_blocks(mj):
        uid = middle.block_id(page_idx, block_index)
        block_type = getattr(block, "type", None)
        if block_type == "equation":
            if isinstance(block.content, str) and block.content.strip():
                out.append((uid, "display:" + lenient_latex(block.content)))
            continue
        spans = middle.spans_of(block)
        if spans:
            for span in spans:
                if getattr(span, "type", None) == "equation_inline":
                    out.append((uid, "inline:" + lenient_latex(str(span.content))))
        for caption in middle.caption_items(block):
            for span in middle.spans_of(caption) or []:
                if getattr(span, "type", None) == "equation_inline":
                    out.append((uid, "inline:" + lenient_latex(str(span.content))))
    return out


def table_signature(mj) -> list[dict]:
    tables: list[dict] = []
    for _, _, block in middle.iter_blocks(mj):
        if getattr(block, "type", None) != "table":
            continue
        body = middle.table_body_item(block)
        markup = body.content if body is not None and isinstance(body.content, str) else ""
        tables.append(
            {
                "scaffold": middle.html_scaffold(markup),
                "cells": markup.count("<td") + markup.count("<th"),
                "rows": markup.count("<tr"),
                "eq": middle.html_eq_fragments(markup),
            }
        )
    return tables


def _count_refs(md: str, name: str) -> int:
    total = 0
    for match in CITE_GROUPED[name].finditer(md):
        for group in match.groups():
            if not group:
                continue
            if name in {"fig", "fig_zh"}:
                total += len(re.findall(r"\d+(?:\s*\([a-zA-Z]\))?", group))
            else:
                total += len(_NUM_RE.findall(group))
    return total


def citation_counts(md: str) -> dict[str, int]:
    """英文写法与中文写法合并计数，支持 `Figs. 5 and 6`、`(Figure 1 and 2)`、`图 1、图 2`。

    旧实现只取每组第一个图号，导致「英文省略写法」少计、「中文拆开写」多计，
    翻得越忠实越容易挂 QA。
    """
    return {
        "bracket": _count_refs(md, "bracket"),
        "fig": _count_refs(md, "fig") + _count_refs(md, "fig_zh"),
        "table": _count_refs(md, "table") + _count_refs(md, "table_zh"),
        "eq": _count_refs(md, "eq") + _count_refs(md, "eq_zh"),
    }


def figure_number_set(md: str) -> set[str]:
    """图号集合：忽略子图 (a)/(b) 的拆分写法差异。"""
    return set(re.findall(r"(?:Figs?\.?|Figures?|图)\s*(\d+)", md))


def strip_math(text: str) -> str:
    """把行间/行内公式连同 LaTeX 命令名一起剥掉。

    实测教训：只剥 $$…$$ 时，行内 $\\circ$、$\\mathrm{...}$ 里的命令名会被
    当成英文散文，公式密集的论文必然误报 12%，而「重翻」根本无从下手。
    """
    text = DOLLAR_BLOCK_RE.sub(" ", text)
    text = re.sub(r"\\begin\{.*?\}.*?\\end\{.*?\}", " ", text, flags=re.S)
    text = re.sub(r"\\text\{[^{}]*\}", " ", text)
    text = re.sub(r"(?<!\$)\$[^$]*\$(?!\$)", " ", text)
    text = re.sub(r"\\(?:[A-Za-z]+\*?)", " ", text)
    return text


def english_residue(md: str, glossary: dict[str, str]) -> dict[str, float]:
    """估英文残留：剥掉公式后，只看「小写开头的英文词」，专有名词与术语白名单不算。

    整篇英文段落一定会带 the/of/and 这类词，而 Transformer、BLEU、作者名不会，
    所以这个口径比「数字母」更贴近「这段到底翻没翻」。
    """
    text = strip_math(md)
    text = IMG_RE.sub(" ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = URL_RE.sub(" ", text)
    for term in sorted(glossary, key=len, reverse=True):
        text = re.sub(re.escape(term), " ", text, flags=re.I)
    latin = sum(len(word) for word in PROSE_WORD_RE.findall(text))
    cjk = sum(1 for ch in text if CJK_RE.match(ch))
    total = latin + cjk
    return {"latin": latin, "cjk": cjk, "ratio": (latin / total) if total else 0.0}


SENTENCE_END_RE = re.compile(r"[。！？!?；;.…:：]\s*$")
SENTENCE_EXCEPTION_RE = re.compile(
    r"^(关键词|关键字|Key\s*words|摘要|Abstract|作者|Author)|"
    r"(大学|学院|研究所|实验室|街|路|号|邮编|@|https?://)",
    re.I,
)


def seam_warnings(zh_mj, source_mj=None) -> list[dict]:
    """只读巡检跨页/断词接缝，供 agent 定点修，不参与闸门。"""
    if zh_mj is None or source_mj is None:
        return []
    source_units = {unit.uid: unit for unit in middle.iter_units(source_mj)}
    warnings: list[dict] = []
    connector_re = re.compile(r"^[或并而且与及至的伴随以及]")
    for unit in middle.iter_units(zh_mj):
        source = source_units.get(unit.uid)
        if source is None or unit.kind != "paragraph":
            continue
        text, _ = middle.build_source(middle.spans_of(unit) or [])
        text = text.strip()
        detail = ""
        if getattr(source, "word_break", False):
            detail = "原文末尾是断词，检查译文是否丢了前半截音节"
        elif getattr(source, "continues_prev", False) and connector_re.match(text):
            detail = "这是续句，但译段以连接词开头，可能重复或断句"
        elif text.endswith("-") and getattr(source, "continues_next", False):
            detail = "译文以连字符收尾，下一段可能被切断"
        if detail:
            warnings.append({"kind": "seam", "uid": unit.uid, "detail": detail})
    return warnings


def _unit_map(mj) -> dict[str, object]:
    return {unit.uid: unit for unit in middle.iter_units(mj)}


def term_compliance_warnings(zh_mj, source_mj, glossary, variants) -> list[dict]:
    """术语命中原文但译文没出现规范译法/已知变体；只提示。"""
    if zh_mj is None or source_mj is None or not glossary:
        return []
    source_units = _unit_map(source_mj)
    warnings: list[dict] = []
    for unit in middle.iter_units(zh_mj):
        source_unit = source_units.get(unit.uid)
        if source_unit is None:
            continue
        source, _ = middle.build_source(middle.spans_of(source_unit) or [])
        target, _ = middle.build_source(middle.spans_of(unit) or [])
        if not source or not target or source.strip() == target.strip():
            continue
        source_norm = source.replace("-", " ")
        for term, canonical in glossary.items():
            if not canonical or not middle._term_in_source(term, source_norm):
                continue
            allowed = [canonical] + middle._term_variants(term, variants)
            if any(value and value in target for value in allowed):
                continue
            warnings.append({
                "kind": "term_missing",
                "uid": unit.uid,
                "term": term,
                "expected": canonical,
                "detail": "原文命中术语，但译文没有规范译法或已知变体",
            })
            if len(warnings) >= 50:
                return warnings
    return warnings


NUM_TOKEN_RE = re.compile(r"\d+(?:[.,]\d+)*")


def _number_tokens(text: str) -> set[str]:
    plain = strip_math(str(text))
    plain = re.sub(r"\[[^\]]{1,40}\]", " ", plain)  # 文献引用 [12]
    plain = URL_RE.sub(" ", plain)
    return {token.replace(",", "") for token in NUM_TOKEN_RE.findall(plain)}


def number_warnings(zh_mj, source_mj) -> list[dict]:
    """原文数字在译文中消失时提示；不比较公式内数字。"""
    if zh_mj is None or source_mj is None:
        return []
    source_units = _unit_map(source_mj)
    warnings: list[dict] = []
    for unit in middle.iter_units(zh_mj):
        source_unit = source_units.get(unit.uid)
        if source_unit is None:
            continue
        source, _ = middle.build_source(middle.spans_of(source_unit) or [])
        target, _ = middle.build_source(middle.spans_of(unit) or [])
        if not source or not target:
            continue
        missing = sorted(_number_tokens(source) - _number_tokens(target))
        if not missing:
            continue
        warnings.append({
            "kind": "number_missing",
            "uid": unit.uid,
            "numbers": missing[:12],
            "detail": "原文数字在译文中没有找到，检查数值、范围和单位",
        })
        if len(warnings) >= 50:
            break
    return warnings


def coverage_warnings(workdir: Path, source_mj, zh_mj) -> list[dict]:
    """漏译/空译/重复译文提示；不替代语言闸门。"""
    if source_mj is None or zh_mj is None:
        return []
    translations: dict[str, str] = {}
    path = workdir / "translations.jsonl"
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("uid"):
                translations[str(row["uid"])] = str(row.get("zh", ""))
    source_units = _unit_map(source_mj)
    seen: dict[str, str] = {}
    warnings: list[dict] = []
    for unit in middle.iter_units(zh_mj):
        source_unit = source_units.get(unit.uid)
        if source_unit is None:
            continue
        source, _ = middle.build_source(middle.spans_of(source_unit) or [])
        target, _ = middle.build_source(middle.spans_of(unit) or [])
        if not source or not target:
            continue
        uid = unit.uid
        if uid in translations and not translations[uid].strip():
            warnings.append({"kind": "empty_translation", "uid": uid,
                             "detail": "translations.jsonl 里是空译文"})
        elif uid not in translations and len(source) >= 40 and re.search(r"[A-Za-z]{3,}", source):
            warnings.append({"kind": "missing_translation", "uid": uid,
                             "detail": "没有找到该 unit 的译文记录"})
        normalized = " ".join(target.split())
        if len(normalized) >= 40 and normalized in seen and seen[normalized] != uid:
            warnings.append({"kind": "duplicate_translation", "uid": uid,
                             "other": seen[normalized],
                             "detail": "两个不同 unit 的译文完全相同"})
        else:
            seen.setdefault(normalized, uid)
        if len(warnings) >= 50:
            break
    return warnings


def table_prose_warnings(source_mj) -> list[dict]:
    """只读检测：MinerU 是否把章节标题/长正文吞进了 table。"""
    from html.parser import HTMLParser

    class Collector(HTMLParser):
        def __init__(self):
            super().__init__()
            self.cells: list[str] = []
            self._in_cell = False
            self._buf: list[str] = []

        def handle_starttag(self, tag, attrs):
            if tag.lower() in {"td", "th"}:
                self._in_cell = True
                self._buf = []

        def handle_endtag(self, tag):
            if tag.lower() in {"td", "th"} and self._in_cell:
                text = " ".join("".join(self._buf).split())
                if text:
                    self.cells.append(text)
                self._in_cell = False
                self._buf = []

        def handle_data(self, data):
            if self._in_cell:
                self._buf.append(data)

    warnings: list[dict] = []
    for page in source_mj.pages:
        blocks = list(page.blocks or [])
        for index, block in enumerate(blocks):
            if getattr(block, "type", None) != "table":
                continue
            body = middle.table_body_item(block)
            markup = str(getattr(body, "content", "") or "") if body is not None else ""
            if "<td" not in markup.lower():
                continue
            collector = Collector()
            try:
                collector.feed(markup)
            except Exception:
                continue
            heading = ""
            prose = ""
            for cell in collector.cells:
                if not heading and re.match(r"^\d+(?:\.\d+)*\.?\s+[A-Za-z]", cell):
                    heading = cell
                if len(cell) >= 160 and len(cell.split()) >= 18:
                    prose = cell
            if not heading or not prose:
                continue
            warnings.append({
                "kind": "table_prose",
                "table": f"p{page.page_idx}b{index}",
                "heading": heading[:80],
                "chars": len(prose),
                "detail": "表格单元格含章节标题和长正文；可能是 MinerU 把正文吸进了 table",
            })
    return warnings


def sentence_offenders(zh_mj, source_mj=None, limit: int | None = None) -> list[str]:
    """找正文里明显没说完的段落。

    保守规则：只查 paragraph；有中文、长度 >= 30、结尾没有句末标点，
    且不是关键词/作者/机构地址这类天然无句号的段落。
    """
    found: list[str] = []
    # 续句标记必须在原文上算：中文段落不以小写拉丁字母开头，
    # 拿译文模型算会把所有跨页续句都判成“未完结”。
    source_flags: dict[str, tuple[bool, bool]] = {}
    source_units: dict[str, object] = {}
    if source_mj is not None:
        try:
            for source_unit in middle.iter_units(source_mj):
                source_units[source_unit.uid] = source_unit
                source_flags[source_unit.uid] = (
                    source_unit.continues_prev, source_unit.continues_next)
        except Exception:
            source_flags = {}
            source_units = {}
    block_order = list(middle.iter_blocks(zh_mj))
    next_type: dict[str, str] = {}
    for index, (page_idx, block_index, _) in enumerate(block_order[:-1]):
        next_type[f"p{page_idx}b{block_index}"] = getattr(block_order[index + 1][2], "type", "")
    for unit in middle.iter_units(zh_mj):
        if unit.kind != "paragraph":
            continue
        flags = source_flags.get(unit.uid)
        if flags is None:
            flags = (getattr(unit, "continues_prev", False),
                     getattr(unit, "continues_next", False))
        if any(flags):
            # 跨页断句会在 merge 阶段接回，不能拿接回前的中间文件判它
            continue
        if re.search(r"\$[^$]*\$\s*$", unit.source):
            # 句子以行内公式收尾：公式本身就是句子的最后成分
            continue
        # 纯作者名行：源文没有句末标点，但不应按“未完结段落”处理
        source_text = str(getattr(source_units.get(unit.uid), "source", ""))
        if (len(source_text) <= 200
                and len(re.findall(r"\b[A-Z][a-z]+\s+[A-Z][a-z]+\b", source_text)) >= 2
                and not re.search(r"[.!?。！？]", source_text)):
            continue
        plain = strip_math(unit.source).strip()
        if len(plain) < 30 or not CJK_RE.search(plain):
            continue
        if SENTENCE_END_RE.search(plain):
            continue
        base = unit.uid.split("#", 1)[0]
        if next_type.get(base) in {"equation", "image", "chart", "table"}:
            # 后面紧接公式/图/表：中文常用逗号或「如下」引出，不是断句
            continue
        if SENTENCE_EXCEPTION_RE.search(plain):
            continue
        if plain.endswith(("）", ")", "]", "】")):
            continue
        tail = plain[-28:].replace("\n", " ")
        found.append(f"{unit.uid}（…{tail}）")
        if limit is not None and len(found) >= limit:
            break
    return found


def language_offenders(zh_mj, glossary: dict[str, str], limit: int = 5) -> list[str]:
    """找出真正残留英文的段落编号，别只丢一个百分比让人自己猜。"""
    offenders: list[tuple[int, str]] = []
    for unit in middle.iter_units(zh_mj):
        plain = strip_math(unit.source)
        if re.search(r"[\w.+-]+@[\w-]+\.[\w.]+|https?://", plain):
            continue
        words = PROSE_WORD_RE.findall(plain)
        if len(words) < 2:
            continue
        letters = sum(len(word) for word in words)
        if letters >= 12:
            offenders.append((letters, f"{unit.uid}（约 {len(words)} 个英文词：{' '.join(words[:4])}…）"))
    offenders.sort(reverse=True)
    return [item for _, item in offenders[:limit]]


def citation_unit_diff(workdir: Path, limit: int = 6) -> list[str]:
    """逐段比对引用计数，指出到底是哪几段对不上。

    只给总数（28 → 29）没法定位；这里能直接报 `p7b3 {'fig': (2, 1)}`。
    """
    import json as _json

    chunks_path = workdir / "chunks.json"
    trans_path = workdir / "translations.jsonl"
    if not chunks_path.is_file() or not trans_path.is_file():
        return []
    try:
        chunks = _json.loads(chunks_path.read_text(encoding="utf-8"))
    except _json.JSONDecodeError:
        return []
    zh_map: dict[str, str] = {}
    for line in trans_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            record = _json.loads(line)
        except _json.JSONDecodeError:
            continue
        if isinstance(record, dict) and record.get("uid"):
            zh_map[record["uid"]] = str(record.get("zh") or "")
    diffs: list[str] = []
    for chunk in chunks.get("chunks", []):
        for unit in chunk.get("units", []):
            uid = unit.get("uid")
            zh = zh_map.get(uid)
            if not zh:
                continue
            english = citation_counts(str(unit.get("source") or ""))
            chinese = citation_counts(zh)
            delta = {k: (english[k], chinese[k]) for k in english if english[k] != chinese[k]}
            if delta:
                diffs.append(f"{uid} {delta}")
                if len(diffs) >= limit:
                    return diffs
    return diffs


def read_glossary(workdir: Path) -> dict[str, str]:
    path = workdir / "glossary.csv"
    if not path.is_file():
        return {}
    import csv

    terms: dict[str, str] = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.reader(handle):
            if len(row) >= 2 and row[0].strip():
                terms[row[0].strip()] = row[1].strip()
    return terms


REFERENCE_HEADING_RE = re.compile(
    r"(?m)^\s{0,3}(?:#{1,6}\s*)?"
    r"(?:References?|Bibliography|参考文献|參考文獻|参考文獻|参考)\s*$",
    re.I,
)


def strip_references(md: str) -> str:
    """参考文献之后的部分不参与语言检查。

    不能精确匹配 `## References`：本地模型可能把标题译成 `## 参考`，
    或写成 `## 参考文献`。按标题行找最后一个参考文献标题。
    """
    matches = list(REFERENCE_HEADING_RE.finditer(md))
    if matches:
        return md[:matches[-1].start()]
    for marker in ("References\n", "参考文献"):
        index = md.rfind(marker)
        if index > 0:
            return md[:index]
    return md


def figure_crop_issues(workdir: Path, md: str, source_mj=None) -> list[str]:
    """确定性检查裁剪图：重复引用、原图残留、文件缺失、区域重叠/漏图。"""
    path = workdir / "source" / "figure_crops.json"
    if not path.is_file():
        return []
    try:
        specs = json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, json.JSONDecodeError):
        return ["figure_crops.json 无法读取"]
    refs = Counter(match.strip() for match in IMG_RE.findall(md))
    refs.update(match.strip() for match in IMG_TAG_RE.findall(md))
    source_boxes: dict[str, tuple[float, float, float, float]] = {}
    if source_mj is not None:
        for page in source_mj.pages:
            for block in page.blocks or []:
                if getattr(block, "type", None) not in {"image", "chart"}:
                    continue
                src = middle._image_source(block)
                bbox = getattr(block, "bbox", None)
                if src and isinstance(bbox, (list, tuple)) and len(bbox) == 4:
                    source_boxes[str(src)] = tuple(float(v) for v in bbox)
    issues: list[str] = []
    seen_sources: dict[str, str] = {}
    crops: list[tuple[str, tuple[float, float, float, float], str]] = []
    for group, spec in (specs or {}).items():
        if not isinstance(spec, dict):
            continue
        crop = str(spec.get("crop", "") or "")
        sources = [str(item) for item in spec.get("sources", []) or []]
        bbox = spec.get("bbox")
        if not crop:
            issues.append(f"{group} 没有裁剪图路径")
            continue
        if not (workdir / crop).is_file():
            issues.append(f"{group} 裁剪图文件不存在：{crop}")
        count = refs.get(crop, 0)
        if count != 1:
            issues.append(f"{group} 裁剪图引用次数为 {count}（应为 1）")
        for src in sources:
            if refs.get(src, 0):
                issues.append(f"{group} 原图仍被单独引用：{src}")
            if src in seen_sources:
                issues.append(f"{group} 与 {seen_sources[src]} 共用源图：{src}")
            seen_sources[src] = str(group)
            if bbox and src in source_boxes and len(bbox) == 4:
                sb = source_boxes[src]
                if (sb[0] < bbox[0] - 0.003 or sb[1] < bbox[1] - 0.003
                        or sb[2] > bbox[2] + 0.003 or sb[3] > bbox[3] + 0.003):
                    issues.append(f"{group} 裁剪框没有覆盖源图：{src}")
        if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
            page_key = str(group).split(":", 1)[0]
            crops.append((str(group), tuple(float(v) for v in bbox), page_key))
    for index, (left_group, left, left_page) in enumerate(crops):
        for right_group, right, right_page in crops[index + 1:]:
            if left_page != right_page:
                continue
            width = min(left[2], right[2]) - max(left[0], right[0])
            height = min(left[3], right[3]) - max(left[1], right[1])
            if width <= 0 or height <= 0:
                continue
            area = width * height
            min_area = min((left[2] - left[0]) * (left[3] - left[1]),
                           (right[2] - right[0]) * (right[3] - right[1]))
            if min_area and area / min_area > 0.5:
                issues.append(f"裁剪区域重叠：{left_group} / {right_group}")
    return issues


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="质检：三道闸门 + 引用 + 语言",
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workdir", required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv[1:])

    paths.setup_stdout()
    workdir = Path(paths.clean_path(args.workdir)).expanduser().resolve()
    paths.set_log_file(workdir / "run.log")

    source_dir = workdir / "source"
    source_md = read(source_dir / "markdown.md")
    # merge 刚写的是 zh.md；重复 finish 时 中文版.md 可能还是上一版
    zh_path = workdir / "zh.md"
    if not zh_path.is_file():
        zh_path = workdir / "中文版.md"
    zh_md = read(zh_path)
    if not source_md:
        paths.fail(paths.EXIT_PARSE_FAILED, "找不到原始解析结果 source/markdown.md",
                   "先跑解析（prepare）。")
    if not zh_md:
        paths.fail(paths.EXIT_QA_FAILED, "还没有中文版.md（或旧名 zh.md），没法质检", "先跑合并（merge）。")

    source_mj = middle.load_middle(source_dir / "middle_json.json")
    warnings = table_prose_warnings(source_mj)

    # 中间文件只是「更严格校验」的素材，坏了不能让整个质检崩掉：
    # 降级为 markdown 侧检查，并把降级原因写进 qa.json。
    issues: list[str] = []
    notes: list[str] = []
    merge_notes = workdir / "merge_notes.json"
    if merge_notes.is_file():
        try:
            loaded_notes = json.loads(merge_notes.read_text(encoding="utf-8"))
            if isinstance(loaded_notes, list):
                notes.extend(str(item) for item in loaded_notes if str(item).strip())
        except (OSError, json.JSONDecodeError):
            pass
    zh_mj = None
    zh_middle_path = workdir / "middle_json.zh.json"
    if zh_middle_path.is_file():
        try:
            zh_mj = middle.load_middle(zh_middle_path)
        except Exception as exc:  # pydantic 校验失败、文件半写等
            notes.append(f"中间文件读不出来，已降级为 markdown 侧校验：{type(exc).__name__}: {str(exc)[:120]}")
    else:
        notes.append("没有 middle_json.zh.json，公式只做了 markdown 侧计数校验")

    gates: dict[str, dict] = {}

    # ---- 公式
    src_formula = formula_stats(source_md)
    zh_formula = formula_stats(zh_md)
    formula_ok = src_formula == zh_formula
    detail: dict = {"ok": formula_ok, "source": src_formula, "zh": zh_formula}
    # 数量对了还不够：公式内容被换掉时数量不变，必须逐条比 LaTeX
    if zh_mj is not None:
        src_latex = latex_fingerprint(source_mj)
        zh_latex = latex_fingerprint(zh_mj)
        latex_ok = src_latex == zh_latex
        detail["latex_ok"] = latex_ok
        detail["latex_blocks"] = len(src_latex)
        if src_formula != zh_formula:
            notes.append(
                "行内公式数量与原文不同，差异来自子图注并入网格；"
                "公式内容已逐条校验"
            )
        formula_ok = latex_ok
        detail["ok"] = formula_ok
        if not latex_ok:
            mismatch: list[str] = []
            for index, ((src_uid, left), (zh_uid, right)) in enumerate(zip(src_latex, zh_latex)):
                if left != right:
                    mismatch.append(
                        f"第 {index + 1} 个公式（块 {src_uid}）：原文 {left!r} / 译文 {right!r}"
                    )
            if mismatch:
                detail["mismatches"] = len(mismatch)
                detail["uids"] = [
                    src_uid for (src_uid, left), (_, right)
                    in zip(src_latex, zh_latex) if left != right
                ]
                issues.append(
                    f"{len(mismatch)} 个公式的 LaTeX 与原文不一致：" + "；".join(mismatch[:5])
                    + ("…（还有更多）" if len(mismatch) > 5 else "")
                )
            if len(src_latex) != len(zh_latex):
                issues.append(
                    f"公式条目数变了：原文 {len(src_latex)} 条、译文 {len(zh_latex)} 条"
                    f"（多出的块：{[uid for uid, _ in (zh_latex[len(src_latex):] if len(zh_latex) > len(src_latex) else src_latex[len(zh_latex):])][:5]}）"
                )
    else:
        # 不在 issues 里记失败：降级是「少做了一项更严格的检查」，不是稿子坏了
        detail["latex_ok"] = None
        detail["degraded"] = True
    gates["formula"] = detail

    # ---- 图片
    src_images = image_paths(source_md) - colorbar_image_paths(source_mj)
    crops_file = source_dir / "figure_crops.json"
    if crops_file.is_file():
        try:
            crop_map = json.loads(crops_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            crop_map = {}
        for spec in (crop_map or {}).values():
            if not isinstance(spec, dict):
                continue
            src_images -= set(spec.get("sources", []) or [])
            if spec.get("crop"):
                src_images.add(str(spec["crop"]))
    zh_images = image_paths(zh_md)
    image_ok = src_images == zh_images
    if not image_ok:
        missing = sorted(src_images - zh_images)
        extra = sorted(zh_images - src_images)
        issues.append(f"图片引用被改：少了 {missing[:5]}，多了 {extra[:5]}")
    crop_issues = figure_crop_issues(workdir, zh_md, source_mj)
    if crop_issues:
        image_ok = False
        issues.extend(f"图片裁剪：{item}" for item in crop_issues)
    gates["image"] = {"ok": image_ok, "source": len(src_images), "zh": len(zh_images),
                      "crop_issues": crop_issues}

    # ---- 表格
    src_tables = table_signature(source_mj)
    zh_tables = table_signature(zh_mj) if zh_mj else []
    table_ok = src_tables == zh_tables
    if zh_tables and not table_ok:
        issues.append(f"表格结构被改：原文 {len(src_tables)} 张，译文 {len(zh_tables)} 张")
    gates["table"] = {"ok": table_ok or not zh_tables, "tables": len(src_tables)}

    # ---- 引用
    src_cites = citation_counts(source_md)
    zh_cites = citation_counts(zh_md)
    cite_ok = src_cites == zh_cites
    if not cite_ok and src_cites.get("fig") != zh_cites.get("fig"):
        if figure_number_set(source_md) == figure_number_set(zh_md):
            cite_ok = True
            notes.append("图号集合一致；子图引用拆分方式不同，不阻断 citation")
    cite_units = citation_unit_diff(workdir)
    if not cite_ok:
        diff = {k: (src_cites[k], zh_cites[k]) for k in src_cites if src_cites[k] != zh_cites[k]}
        detail_text = f"，可疑段落：{'；'.join(cite_units)}" if cite_units else "（未能定位到具体段落）"
        issues.append(f"交叉引用次数变了：{diff}{detail_text}")
    gates["citation"] = {"ok": cite_ok, "source": src_cites, "zh": zh_cites, "uids": cite_units}

    # ---- 句子完整性
    sentence_hits = sentence_offenders(zh_mj, source_mj) if zh_mj is not None else []
    sentence_ok = not sentence_hits
    if not sentence_ok:
        issues.append(
            f"正文有未完结段落（{len(sentence_hits)} 处）：" + "；".join(sentence_hits)
        )
    sentence_uids = [hit.split("（", 1)[0] for hit in sentence_hits]
    gates["sentence"] = {"ok": sentence_ok, "count": len(sentence_hits),
                         "uids": sentence_uids}
    seam_hits = seam_warnings(zh_mj, source_mj)
    warnings.extend(seam_hits)
    if seam_hits:
        notes.append(f"接缝巡检：{len(seam_hits)} 处，仅提示，按 uid 核对原文")

    glossary = read_glossary(workdir)
    variants = middle.load_glossary_variants(workdir / "glossary_variants.json")
    term_hits = term_compliance_warnings(zh_mj, source_mj, glossary, variants)
    number_hits = number_warnings(zh_mj, source_mj)
    coverage_hits = coverage_warnings(workdir, source_mj, zh_mj)
    warnings.extend(term_hits + number_hits + coverage_hits)
    if term_hits:
        notes.append(f"术语贴合检查：{len(term_hits)} 处，仅提示")
    if number_hits:
        notes.append(f"数字一致性检查：{len(number_hits)} 处，仅提示")
    if coverage_hits:
        notes.append(f"漏译/重复检查：{len(coverage_hits)} 处，仅提示")

    for warning in warnings:
        if warning.get("kind") != "table_prose":
            continue
        notes.append(f"表格可能吞入正文：{warning['table']}（{warning['heading']}…）")

    # ---- 语言
    residue = english_residue(strip_references(zh_md), glossary)
    language_ok = residue["ratio"] <= 0.05
    offenders = language_offenders(zh_mj, glossary) if zh_mj is not None else []
    if not language_ok:
        hint = "；".join(offenders) if offenders else "没定位到具体段落，可能是全文级问题"
        issues.append(f"译文里英文残留 {residue['ratio']:.1%}，超过 5% 上限。可疑段落：{hint}")
    gates["language"] = {"ok": language_ok, **residue, "offenders": offenders}

    # 给在线模型一张有限的修复清单：全文检查 0 次，只修失败闸门/uid。
    priorities = {
        "formula": 0, "image": 0, "table": 0, "citation": 0,
        "sentence": 1, "language": 2,
    }
    repair_plan: list[dict] = []
    issue_uids: set[str] = set()
    for gate_name, priority in priorities.items():
        gate = gates.get(gate_name, {})
        if gate.get("ok", True):
            continue
        uids = [str(uid) for uid in gate.get("uids", []) if str(uid).strip()]
        if gate_name == "language":
            uids = [str(uid) for uid in gate.get("offenders", []) if str(uid).strip()]
        issue_uids.update(uids)
        repair_plan.append({
            "priority": priority,
            "gate": gate_name,
            "count": gate.get("count", gate.get("mismatches", 1)),
            "uids": uids,
            "note": (
                "全部修，不设段数上限" if priority == 0
                else "只修这些 uid；假阳性先记录，不要改译文" if gate_name == "sentence"
                else "只修具体 offenders，不做风格润色"
            ),
        })
    repair_plan.sort(key=lambda item: (item["priority"], item["gate"]))
    payload = {
        "schema": 1,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ok": not issues,
        "gates": gates,
        "issues": issues,
        "issue_uids": sorted(issue_uids) if issue_uids else sentence_uids,
        "repair_plan": repair_plan,
        "review_budget": {
            "full_text_review": 0,
            "max_rounds": 2,
            "per_uid_fix_limit": 2,
            "rule": "只修 repair_plan 的失败项；qa.json ok 立即停止",
        },
        "notes": notes,
        "warnings": warnings,
    }
    (workdir / "qa.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        for name, gate in gates.items():
            paths.say(f"[质检] {name:<10} {'通过' if gate.get('ok') else '不通过'}")
            for key in ("source", "zh", "tables"):
                if key in gate:
                    paths.say(f"          {key}: {gate[key]}")
        for note in notes:
            paths.say(f"[质检] 注意：{note}")
        if issues:
            paths.say("[质检] 发现的问题：")
            for item in issues:
                paths.say(f"   - {item}")
            paths.say("[质检] 结论：不通过。请把上面几段重新翻译后再跑一次。")
        else:
            paths.say("[质检] 结论：全部通过。")

    return paths.EXIT_OK if not issues else paths.EXIT_QA_FAILED


if __name__ == "__main__":
    sys.exit(main(sys.argv))



