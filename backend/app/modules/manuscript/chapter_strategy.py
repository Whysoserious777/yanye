"""按章节任务辨别证据线索。线索仅用于排序，不等同于已核实的事实。"""

import re
from pathlib import Path

_GUIDES = dict(
    section.strip().split("\n", 1)
    for section in Path(__file__)
    .with_name("academic.md")
    .read_text("utf8")
    .split("## ")
    if section.strip()
)


def guide(role, kind):
    keys = ["common", "related" if role == "review" else role]
    if kind in {"empirical", "review"}:
        keys.append(kind)
    if role == "experiment" and kind == "empirical":
        keys.append("design")
    return "\n".join(_GUIDES[k] for k in keys)


GUIDANCE = {
    "intro": "从问题背景、概念定义到研究动机逐步收窄。区分公认背景与尚待验证的研究问题，不提前宣称本文成果。",
    "review": "按技术路线或争议组织多篇文献，比较年份、假设和适用场景。每个论断紧邻对应引用，避免逐篇罗列、为凑数量引用或按年份推断优劣。",
    "method": "交代输入输出、假设、算法定义、关键步骤和适用边界。区分原论文方法与本文拟议改动，不能把不同来源的步骤拼成同一个已验证算法。",
    "experiment": "逐项核对数据集、划分、基线、指标定义、单位和实验条件。跨论文设置不一致时分别报告，不计算胜负或提升幅度。表格空值不能视为零。",
    "discussion": "结合已写内容讨论限制、反例与替代解释。结论只概括已有发现，保留不确定性，不引入未经验证的新结果。",
    "general": "围绕本章要点核对概念、依据及适用范围。",
}

# 每组线索代表一种互补信息，避免堆叠同一类高频词。
PATTERNS = {
    "intro": (
        r"背景|动机|挑战|background|motivat|challenge",
        r"定义|是指|defin|refers to",
    ),
    "review": (
        r"相关工作|研究现状|related work|prior work|survey",
        r"比较|对比|相比|compar|in contrast|unlike",
    ),
    "method": (
        r"定义|假设|输入|输出|defini|assum|input|output",
        r"算法|步骤|流程|伪代码|algorithm|procedure|pseudocode",
        r"复杂度|收敛|限制|complexity|convergen|constraint",
    ),
    "experiment": (
        r"数据集|基线|实验设置|样本|dataset|baseline|experimental setup|split",
        r"指标|准确率|精度|延迟|吞吐|耗时|accuracy|metric|latency|throughput|runtime",
        r"(?:表|图|table|fig(?:ure)?\.?)\s*\d|\d\s*(?:%|％|ms\b|秒|hours?\b)",
    ),
    "discussion": (
        r"局限|限制|不足|limitation|threats to validity",
        r"反例|然而|失败|however|failure|counterexample",
    ),
}
CUES = {
    role: tuple(re.compile(s, re.IGNORECASE) for s in patterns)
    for role, patterns in PATTERNS.items()
}


def signals(role, hit):
    text = f"{hit.get('section') or hit.get('section_path') or ''} {hit['text']}"
    return {i for i, p in enumerate(CUES.get(role, ())) if p.search(text)}


def instruction(role, context):
    rule = GUIDANCE[role]
    if role == "experiment":
        if context.get("kind") == "review":
            rule += "本稿为综述，只归纳原文实验，不要求个人实验。"
        elif context.get("materials"):
            rule += "个人结果仅可来自 materials 中明确标注的实测记录，核对表头和单位。方案、示例与文献数据不能当作实测。"
        else:
            rule += (
                "没有选入用户材料。可写实验方案、引用文献结果，个人实测结果留待补充。"
            )
        if context.get("kind") == "empirical":
            rule += (
                "先定义干预、基准组、观测时点和比较方向，明确控制变量怎样保持不变。"
                "相关性须定义两个可度量的量，不能直接把类别编号当连续变量。"
                "对收益与代价的联合假设，分别写出相对同一基准的差值方向，两个条件同时成立才算支持；"
                "区分组内差值与组间差值的变化。说明重复试验、不确定性及无法判定的情形。"
                "没有实测时用拟议语气，不替作者宣称因果关系成立。"
            )
    return rule
