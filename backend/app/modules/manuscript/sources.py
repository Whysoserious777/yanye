"""生成单文件 Markdown 及可离线编辑的 LaTeX 工程。"""

import re
from base64 import b64encode
from html import escape
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile


def math_source(parts):
    prefix, top, bottom = parts
    return prefix + (rf"\frac{{{top}}}{{{bottom}}}" if top else "")


def md(text):
    value = re.sub(r"([\\*|$~])", r"\\\1", escape(text, quote=False))
    # 正文中的链接和图片语法按原文显示，只有快照内的插图允许嵌入。
    value = value.replace("](", r"]\(").replace("]:", r"]\:")
    value = value.replace("`", r"\`")
    value = re.sub(r"(?<!\w)_|_(?!\w)", r"\\_", value)
    return re.sub(r"(?m)^([#>+-]) ", r"\\\1 ", value).replace("\n", "<br>")


def markdown(blocks):
    lines = []
    for kind, value in blocks:
        if kind == "title":
            lines.append("# " + md(value))
        elif kind == "heading":
            level, title = value
            lines.append("#" * (level + 1) + " " + md(title))
        elif kind == "figure":
            data, ext, caption, _ = value
            mime = "jpeg" if ext == "jpg" else ext
            encoded = b64encode(data).decode("ascii")
            lines.extend(
                [f"![figure](data:image/{mime};base64,{encoded})", md(caption)]
            )
        elif kind == "formula":
            lines.append("$$\n" + math_source(value) + "\n$$")
        elif kind == "table":
            rows = ["| " + " | ".join(map(md, row)) + " |" for row in value]
            rows.insert(1, "|" + " --- |" * len(value[0]))
            lines.append("\n".join(rows))
        else:
            lines.append(md(value))
    return ("\n\n".join(lines) + "\n").encode()


SPECIAL = str.maketrans(
    {
        **{c: "\\" + c for c in "#$%&_{}"},
        "\\": r"\textbackslash{}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
    }
)


def tex(text):
    return text.translate(SPECIAL)


PREAMBLE = r"""\documentclass[11pt,a4paper]{article}
\usepackage[margin=25mm]{geometry}
\usepackage{xeCJK,graphicx,tabularx}
\IfFontExistsTF{SimSun}{\setCJKmainfont{SimSun}}{\setCJKmainfont{FandolSong-Regular.otf}}
\setlength{\parindent}{0pt}
\setlength{\parskip}{5pt}
\setlength{\emergencystretch}{2em}
\begin{document}"""


def latex(blocks):
    stream = BytesIO()
    lines, refs = [PREAMBLE], []
    with ZipFile(stream, "w", ZIP_DEFLATED) as package:
        for index, (kind, value) in enumerate(blocks):
            if kind == "title":
                lines.append(r"\begin{center}\Large " + tex(value) + r"\end{center}")
            elif kind == "heading":
                level, title = value
                lines.append(
                    "\\" + "sub" * (level - 1) + "section*{" + tex(title) + "}"
                )
            elif kind == "figure":
                data, suffix, caption, _ = value
                name = f"images/figure-{index}.{suffix}"
                package.writestr(name, data)
                lines.append(
                    r"\begin{center}\includegraphics[width=.52\linewidth,height=.4\textheight,"
                    rf"keepaspectratio]{{{name}}}\par {tex(caption)}\end{{center}}"
                )
            elif kind == "table":
                cols = "X" * len(value[0])
                rows = [" & ".join(map(tex, row)) + r" \\" for row in value]
                rows.insert(1, r"\hline")
                lines.append(
                    "\n".join(
                        [
                            rf"\begin{{tabularx}}{{\linewidth}}{{{cols}}}\hline",
                            *rows,
                            r"\hline\end{tabularx}",
                        ]
                    )
                )
            elif kind == "formula":
                lines.append(r"\[" + math_source(value) + r"\]")
            elif kind == "reference":
                refs.append(r"\noindent " + tex(value) + r"\par")
            else:
                lines.append(tex(value) + r"\par")
        if refs:
            lines.append(r"\input{references.tex}")
            package.writestr("references.tex", "\n".join(refs))
        lines.append(r"\end{document}")
        package.writestr("main.tex", "\n\n".join(lines))
    return stream.getvalue()
