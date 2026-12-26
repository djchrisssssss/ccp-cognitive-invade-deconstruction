#!/usr/bin/env python3
"""Typeset both language versions as PDF with markdown-it-py and Tectonic."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/djchrisssssss/ccp-cognitive-invade-deconstruction"
VERSION = "1.0.0"
DATE = "2026-12-26"
DOI = ""  # version DOI, printed under the author line when set
STATUS = {"en": "Working paper, not peer reviewed", "zh-TW": "工作論文，未經同儕審查"}
EPOCH = "1798243200"  # 2026-12-26T00:00:00Z
NAMES = {"en": "ccp-cognitive-warfare-taiwan-en", "zh-TW": "ccp-cognitive-warfare-taiwan-zh-TW"}
MD = MarkdownIt("commonmark", {"html": False}).enable("table")
ESC = str.maketrans({**{c: "\\" + c for c in "#$%&_{}"},
                     "\\": r"\textbackslash{}", "^": r"\textasciicircum{}", "~": r"\textasciitilde{}",
                     "→": r"$\rightarrow$", "×": r"$\times$", "\ufe0f": "", "⚠": r"\warn{}"})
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
            parts.append(r"\url{" + m[0].replace("%", r"\%").replace("#", r"\#") + "}")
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
    if node.type == "table":
        return table(node)
    raise ValueError(f"Unexpected block {node.type}")


def table(node):
    rows = [[inline(c) for c in row.children] for section in node.children for row in section.children]
    if rows[0][0] in ("Label", "標籤"):
        widths = [20, 47, 33]
    elif rows[0][1].startswith(("Possible methods", "可能的手段")):
        widths = [27, 43, 30]
    else:
        widths = [24, 28, 48]
    spec = "".join(r">{\raggedright\arraybackslash}p{" + f"{w / 100:.2f}" + r"\tablewidth}" for w in widths)
    lines = [r"\begingroup\small\setlength{\tabcolsep}{4pt}\renewcommand{\arraystretch}{1.15}",
             r"\tablewidth=\dimexpr\linewidth-4\tabcolsep\relax",
             r"\begin{longtable}{@{}" + spec + r"@{}}", r"\toprule",
             " & ".join(r"\sffamily\bfseries\color{sea} " + c for c in rows[0])
             + r" \\ \midrule\endhead", r"\bottomrule\endfoot"]
    lines += [" & ".join(r) + r" \\[3pt]" for r in rows[1:]]
    return "\n".join(lines + [r"\end{longtable}\endgroup"])


def render(directory, lang):
    source = ROOT / "docs" / lang / "README.md"
    nodes = SyntaxTreeNode(MD.parse(source.read_text(encoding="utf-8"))).children
    title = nodes[0].children[0].content
    main, subtitle = re.split("：|: ", title, maxsplit=1)
    result = [r"\paperTitle{" + text(main) + "}{" + text(subtitle) + "}"]
    for i, node in enumerate(nodes[1:], 1):
        if node.type == "hr":
            continue
        if node.type != "heading":
            ref = (re.match(REF + r"\s+", node.children[0].content)
                   if node.type == "paragraph" else None)
            if ref:
                body = SyntaxTreeNode(MD.parseInline(node.children[0].content[ref.end():]))
                result.append(r"\entry{" + ref[1] + "}{" + "".join(map(inline, body.children)) + "}")
            else:
                result.append(block(node))
            continue
        name = node.children[0].content
        after = nodes[i + 1] if i + 1 < len(nodes) else None
        if name.startswith(("References", "引用來源")):
            result.append(r"\clearpage\footnotesize\setlength{\parskip}{3pt}")
        if name.startswith(("Part ", "第")) and node.tag == "h2" and after is not None:
            command = "paperPart"
        else:
            command = {"h2": "section", "h3": "subsection", "h4": "subsubsection"}[node.tag]
        space = {"paperPart": 16, "section": 10}.get(command, 6)
        result.append(rf"\Needspace{{{space}\baselineskip}}\{command}" + r"{\texorpdfstring{"
                      + inline(node.children[0]) + "}{" + name.translate(PLAIN) + "}}")
    out = (ROOT / "latex/paper.tex").read_text(encoding="utf-8")
    for key, value in {"@LANGUAGE@": r"\Chinesetrue" if lang == "zh-TW" else "", "@LANG@": lang,
                       "@TITLE@": title.translate(ESC), "@SHORT@": text(main), "@VERSION@": VERSION,
                       "@DATE@": DATE, "@STATUS@": STATUS[lang],
                       "@DOI@": rf"\quad\href{{https://doi.org/{DOI}}}{{doi:{DOI}}}" if DOI else "", "@BODY@": "\n\n".join(result)}.items():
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
        shutil.copyfile(tex.with_suffix(".pdf"), destination)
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
