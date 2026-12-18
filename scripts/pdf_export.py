#!/usr/bin/env python3
"""把最终 Markdown 导出成 PDF（本地浏览器打印，不联网）。"""
from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
from pathlib import Path

MATH_BLOCK = re.compile(r"\$\$(.+?)\$\$", re.S)
MATH_INLINE = re.compile(r"(?<!\$)\$(?!\$)(.+?)(?<!\$)\$(?!\$)", re.S)
TAG = re.compile(r"\\tag\{([^}]+)\}")

CSS = """
@page { size: A4; margin: 16mm 14mm 18mm; }
* { box-sizing: border-box; }
body { margin: 0; color: #111827; background: #fff;
       font: 14px/1.75 "Microsoft YaHei", "Segoe UI", sans-serif; }
h1 { font-size: 23px; line-height: 1.35; margin: 0 0 14px; }
h2 { font-size: 18px; margin: 22px 0 8px; padding-top: 8px;
     border-top: 1px solid #e5e7eb; break-after: avoid; }
h3 { font-size: 15px; margin: 16px 0 6px; break-after: avoid; }
p { margin: 0 0 10px; text-align: justify; }
a { color: #0f766e; }
img { display: block; max-width: 100%; height: auto; margin: 12px auto 6px;
      break-inside: avoid; }
table { width: 100%; border-collapse: collapse; margin: 12px 0 16px;
        font-size: 11px; table-layout: auto; }
th, td { border: 1px solid #cbd5e1; padding: 5px 6px; text-align: left;
         vertical-align: top; overflow-wrap: break-word; }
th:first-child, td:first-child { min-width: 8em; }
th { background: #f1f5f9; font-weight: 700; }
tr { break-inside: avoid; }
pre, code { font-family: Consolas, "Courier New", monospace; font-size: 11px;
            white-space: pre-wrap; overflow-wrap: anywhere; }
pre { background: #f8fafc; border: 1px solid #e2e8f0; padding: 8px 10px; }
blockquote { border-left: 3px solid #99f6e4; margin: 10px 0; padding: 4px 10px;
             color: #475569; background: #f0fdfa; }
.math-block { overflow-x: auto; margin: 14px 0 16px; padding: 8px 10px;
              background: #f8fafc; border-left: 3px solid #5eead4; }
.math-block math { font-size: 18px; }
math { font-family: "Cambria Math", "Latin Modern Math", serif; }
.eqno { float: right; color: #64748b; font-size: 11px; }
small, .docvortex-page-footnote { color: #64748b; font-size: 10px; }
"""


def _find_browser() -> str:
    candidates = [
        os.environ.get("PAPER2ZH_BROWSER", ""),
        shutil.which("msedge") or "",
        shutil.which("chrome") or "",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    raise RuntimeError("找不到 Edge/Chrome。请安装 Edge，或设置 PAPER2ZH_BROWSER 指向浏览器可执行文件。")


def _mathml(latex: str) -> tuple[str, str]:
    from latex2mathml.converter import convert as latex_to_mathml
    number = ""
    match = TAG.search(latex)
    if match:
        number = match.group(1)
        latex = TAG.sub("", latex).strip()
    try:
        return latex_to_mathml(latex, display="block"), number
    except Exception:
        return "<code>" + html.escape(latex) + "</code>", number


def markdown_to_html(md_text: str, workdir: Path, title: str) -> str:
    """Markdown → 带 MathML 的 HTML；代码/HTML 原材料原样保留。"""
    from latex2mathml.converter import convert as latex_to_mathml
    from markdown_it import MarkdownIt

    def block_repl(match):
        body, number = _mathml(match.group(1).strip())
        suffix = f'<span class="eqno">({html.escape(number)})</span>' if number else ""
        return f'<div class="math-block">{suffix}{body}</div>'

    text = MATH_BLOCK.sub(block_repl, md_text)

    def inline_repl(match):
        try:
            return latex_to_mathml(match.group(1).strip(), display="inline")
        except Exception:
            return "$" + match.group(1) + "$"

    text = MATH_INLINE.sub(inline_repl, text)
    body = MarkdownIt("commonmark", {"html": True}).enable("table").render(text)
    base = workdir.resolve().as_uri() + "/"
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        f'<base href="{base}"><title>{html.escape(title)}</title>'
        f'<style>{CSS}</style></head><body>{body}</body></html>'
    )


def export_pdf(workdir: Path, md_name: str, pdf_name: str) -> Path:
    workdir = Path(workdir).expanduser().resolve()
    md_path = workdir / md_name
    if not md_path.is_file():
        raise RuntimeError(f"找不到 {md_path}")
    browser = _find_browser()
    html_path = workdir / f"._{md_path.stem}.pdf.html"
    pdf_path = workdir / pdf_name
    html_path.write_text(
        markdown_to_html(md_path.read_text(encoding="utf-8"), workdir, md_path.stem),
        encoding="utf-8",
    )
    profile = workdir / ".pdf-browser-profile"
    profile.mkdir(exist_ok=True)
    try:
        result = subprocess.run(
            [browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
             f"--user-data-dir={profile}", f"--print-to-pdf={pdf_path}",
             html_path.as_uri()],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=180,
        )
    finally:
        try:
            html_path.unlink()
        except OSError:
            pass
        shutil.rmtree(profile, ignore_errors=True)
    if result.returncode != 0 or not pdf_path.is_file() or pdf_path.stat().st_size < 1000:
        detail = (result.stderr or result.stdout or "").strip().splitlines()
        raise RuntimeError(
            f"浏览器打印 PDF 失败（退出码 {result.returncode}）" +
            (f"：{detail[-1]}" if detail else "")
        )
    return pdf_path


def export_pdfs(workdir: Path) -> list[Path]:
    workdir = Path(workdir).expanduser().resolve()
    files = []
    for md_name, pdf_name in (("中文版.md", "中文版.pdf"), ("中英对照.md", "中英对照.pdf")):
        if (workdir / md_name).is_file():
            files.append(export_pdf(workdir, md_name, pdf_name))
    if not files:
        raise RuntimeError(f"{workdir} 里没有中文版.md / 中英对照.md，请先 finish")
    return files


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 2:
        raise SystemExit("用法：python pdf_export.py <workdir>")
    for path in export_pdfs(Path(sys.argv[1])):
        print(path)
