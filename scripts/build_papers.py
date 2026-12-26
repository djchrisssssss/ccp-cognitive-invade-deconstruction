#!/usr/bin/env python3
"""Typeset both language versions as PDF with markdown-it-py and Tectonic."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import tempfile

from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode
from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/djchrisssssss/ccp-cognitive-invade-deconstruction"
VERSION = "1.0.0"
DOI = "10.5281/zenodo.25656424"  # version DOI, printed under the author line when set
STATUS = {"en": "Working paper, not peer reviewed", "zh-TW": "工作論文，未經同儕審查"}
EPOCH = "1798243200"  # 2026-12-26T00:00:00Z
NAMES = {"en": "ccp-cognitive-warfare-taiwan-en", "zh-TW": "ccp-cognitive-warfare-taiwan-zh-TW"}
OTHER = {"en": "中共對台網路認知作戰：結構、技術與操作鏈全解構",
         "zh-TW": "CCP Cognitive Warfare Against Taiwan: Deconstructing Structure, Technology & Operational Chains"}
DATES = {"en": "26 December 2026", "zh-TW": "2026 年 12 月 26 日"}
WORDS = {"en": ("Abstract", "Contents", "Table"), "zh-TW": ("摘要", "目錄", "表")}
CAPTIONS = {"en": ["Evidence labels", "Where the name \"Chinese Taipei\" appears", "Target types, possible methods and possible purposes"],
            "zh-TW": ["證據標籤", "「Chinese Taipei」名稱的出現場景", "操控對象類型、可能的手段與目的"]}
MD = MarkdownIt("commonmark", {"html": False}).enable("table")
ESC = str.maketrans({**{c: "\\" + c for c in "#$%&_{}"},
                     "\\": r"\textbackslash{}", "^": r"\textasciicircum{}", "~": r"\textasciitilde{}",
                     "→": r"$\rightarrow$", "─": "—", "×": r"$\times$", "\ufe0f": "", "⚠": r"\warn{}"})
PLAIN = {c: ESC[c] for c in map(ord, "#$%&_{}")}
REF = r"\[(\d+b?)\]"
URL = re.compile(r"https?://[!-~]*[!-~](?<![).,;])")


def text(s):
    s = re.sub(r'"([^"]+)"', r"“\1”", s)
    parts, start = [], 0
    for m in re.finditer(REF + "|" + URL.pattern, s):
        parts.append(s[start:m.start()].translate(ESC))
        if m[1]:
            parts.append(rf"\hyperlink{{ref{m[1]}}}{{[{m[1]}]}}")
        else:
            url = m[0].replace("%", r"\%").replace("#", r"\#")
            scheme, rest = url.split("//", 1)
            parts.append(rf"\href{{{url}}}{{\mbox{{{scheme}//}}\nolinkurl{{{rest}}}}}")
        start = m.end()
    return "".join(parts) + s[start:].translate(ESC)


def inline(node):
    kind = node.type
    if kind == "text":
        # CommonMark leaves ** around some CJK phrases adjacent to punctuation.
        return re.sub(r"\*\*(.+?)\*\*", r"\\textbf{\1}", text(node.content))
    if kind == "softbreak":
        return " "
    if kind == "hardbreak":
        return r"\\"
    if kind == "code_inline":
        return r"\nolinkurl{" + node.content + "}"
    body = "".join(map(inline, node.children))
    if kind == "link":
        return r"\href{" + node.attrs["href"].replace("%", r"\%") + "}{" + body + "}"
    if kind == "strong":
        return r"\textbf{" + body + "}"
    if kind == "em":
        return r"\emph{" + body + "}"
    if kind in ("inline", "td", "th", "paragraph"):
        return body
    raise ValueError(f"Unexpected inline node {kind}: {node.content}")


def item(node):
    return "\n\n".join(block(child) for child in node.children)


def block(node):
    if node.type == "paragraph":
        return inline(node)
    if node.type in ("bullet_list", "ordered_list"):
        env = "itemize" if node.type == "bullet_list" else "enumerate"
        return (r"\begin{" + env + "}\n" + "\n".join(r"\item " + item(i) for i in node.children)
                + "\n" + r"\end{" + env + "}")
    raise ValueError(f"Unexpected block {node.type}")


def table(node, lang, number):
    rows = [[inline(c) for c in row.children] for section in node.children for row in section.children]
    widths = [[25, 45, 30], [27, 18, 55], [22, 48, 30]][number - 1]
    env = "table" if number == 1 else "table*"
    spec = "".join(r">{\raggedright\arraybackslash}p{" + f"{w / 100:.2f}" + r"\tablewidth}" for w in widths)
    lines = [rf"\begin{{{env}}}[!tp]", r"\caption{" + text(CAPTIONS[lang][number - 1]) + "}",
             r"\tablefont\setlength{\tabcolsep}{4pt}\setlength{\parindent}{0pt}",
             r"\tablewidth=\dimexpr\linewidth-4\tabcolsep\relax",
             r"\begin{tabular}{@{}" + spec + r"@{}}", r"\toprule",
             " & ".join(r"\textbf{" + c + "}" for c in rows[0]) + r" \\ \midrule"]
    # \hspace{0pt} lets TeX hyphenate the first word of a narrow cell.
    lines += [" & ".join(r"\hspace{0pt}" + c for c in r) + r" \\[2pt]" for r in rows[1:]]
    return "\n".join(lines + [r"\bottomrule\end{tabular}", rf"\end{{{env}}}"])


def render(directory, lang):
    source = ROOT / "docs" / lang / "README.md"
    nodes = SyntaxTreeNode(MD.parse(source.read_text(encoding="utf-8"))).children
    title = nodes[0].children[0].content
    main, subtitle = re.split("：|: ", title, maxsplit=1)
    result, abstract, number, first = [], [], 0, 2
    if nodes[1].children[0].content != WORDS[lang][0]:
        raise ValueError(f"No abstract after the title in {lang}")
    while nodes[first].type == "paragraph":
        abstract.append(block(nodes[first]))
        first += 1
    for i, node in enumerate(nodes[first:], first):
        if node.type == "hr":
            continue
        if node.type == "table":
            number += 1  # tables float, so the text names each one
            result[-1] += f"（表 {number}）" if lang == "zh-TW" else rf" \mbox{{(Table {number})}}"
            result.append(table(node, lang, number))
            continue
        if node.type != "heading":
            ref = (re.match(REF + r"\s+", node.children[0].content)
                   if node.type == "paragraph" else None)
            if ref:
                body = SyntaxTreeNode(MD.parseInline(node.children[0].content[ref.end():]))
                result.append(r"\entry{" + ref[1] + "}{" + "".join(map(inline, body.children)) + "}")
            else:
                lead = node.type == "paragraph" and re.fullmatch(r"\*\*[^*]+\*\*", node.children[0].content)
                result.append((r"\Needspace{4\baselineskip}" if lead else "") + block(node))
            continue
        name = node.children[0].content
        after = nodes[i + 1] if i + 1 < len(nodes) else None
        if name.startswith(("References", "引用來源")):
            result.append(r"\clearpage")
        if name.startswith(("Part ", "第")) and node.tag == "h2" and after is not None:
            command = "paperPart"
        else:
            command = {"h2": "section", "h3": "subsection", "h4": "subsubsection"}[node.tag]
        space = {"paperPart": 12, "section": 8}.get(command, 5)
        result.append(rf"\Needspace{{{space}\baselineskip}}\{command}" + r"{\texorpdfstring{"
                      + inline(node.children[0]) + "}{" + name.translate(PLAIN) + "}}")
        if name.startswith(("References", "引用來源")):
            result.append(r"\referencefont")
    out = (ROOT / "latex/paper.tex").read_text(encoding="utf-8")
    for key, value in {"@LANGUAGE@": r"\Chinesetrue" if lang == "zh-TW" else "", "@LANG@": lang,
                       "@TITLE@": title.translate(ESC), "@SHORT@": text(main), "@VERSION@": VERSION,
                       "@MAIN@": text(main), "@SUBTITLE@": text(subtitle), "@OTHER@": text(OTHER[lang]),
                       "@DATE@": DATES[lang], "@STATUS@": STATUS[lang], "@ABSTRACT@": "\n\n".join(abstract),
                       "@ABSTRACTNAME@": WORDS[lang][0], "@CONTENTSNAME@": WORDS[lang][1], "@TABLENAME@": WORDS[lang][2],
                       "@DOI@": rf"\quad\textbullet\quad\href{{https://doi.org/{DOI}}}{{doi:{DOI}}}" if DOI else "", "@BODY@": "\n\n".join(result)}.items():
        out = out.replace(key, value)
    targets = re.findall(r"\\entry\{(\d+b?)\}", out)
    cited = set(re.findall(r"\\hyperlink\{ref(\d+b?)\}", out))
    if cited - set(targets):
        raise ValueError(f"No bibliography entry in {lang} for: {sorted(cited - set(targets))}")
    if len(targets) != len(set(targets)):
        raise ValueError(f"Duplicate bibliography entries in {lang}")
    tex = directory / (NAMES[lang] + ".tex")
    tex.write_text(out, encoding="utf-8")
    return tex


def fix_text_layer(source, destination):
    """Map the marks that Songti TC reports as vertical forms back to U+3001 and U+3002."""
    writer = PdfWriter(clone_from=PdfReader(source))
    for obj in writer._objects:
        obj = obj.get_object() if obj is not None else None
        if not isinstance(obj, dict) or "/ToUnicode" not in obj:
            continue
        cmap = obj["/ToUnicode"].get_object()
        data = cmap.get_data()
        fixed = re.sub(rb"(?i)<FE11>(?=\s*\n)", b"<3001>", re.sub(rb"(?i)<FE12>(?=\s*\n)", b"<3002>", data))
        if fixed != data:
            cmap.set_data(fixed)
    writer.write(destination)


def build(lang, output):
    with tempfile.TemporaryDirectory() as tmp:
        tex = render(Path(tmp), lang)
        run = subprocess.run(["tectonic", "-Z", "deterministic-mode", "--keep-logs", tex.name], cwd=tmp,
                             env={**os.environ, "SOURCE_DATE_EPOCH": EPOCH}, capture_output=True, text=True)
        if run.returncode:
            raise RuntimeError(run.stdout[-3000:] + run.stderr[-3000:])
        if "Missing character:" in tex.with_suffix(".log").read_text(encoding="utf-8"):
            raise ValueError(f"Missing glyphs in {lang}")
        destination = output / tex.with_suffix(".pdf").name
        fix_text_layer(tex.with_suffix(".pdf"), destination)
        return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "output/pdf")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor() as pool:
        for path in pool.map(lambda lang: build(lang, args.output), NAMES):
            print(path)


if __name__ == "__main__":
    main()
