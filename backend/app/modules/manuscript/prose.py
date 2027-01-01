"""识别正文中的写作过程和近乎照搬的长句，不直接裁剪用户正文。"""

import re

from app.core.exceptions import fail

SCOPE = re.compile(
    r"(?:所选|选取的|检索到的|所给|上述|这|仅覆盖)?[0-9零一二三四五六七八九十百两多余]+篇代表(?:作|性(?:论文|文献|研究))"
    r"|(?:以|所选|选取|选定|选用|检索到的|覆盖|所涉|这|上述|纳入|所给|基于)[零一二三四五六七八九十百两多余0-9]+篇(?:工作|研究|文献|论文)"
    r"|(?:当前|给定|所给|提供的|现有)(?:节选|片段|检索结果|文献库)"
    r"|(?:所给|其|该文|论文|文献)节选(?:中)?(?:缺乏|没有提供|不涉及|缺少)"
    r"|(?:节选|检索片段)(?:中)?(?:未|没有|不足|仅|无法|不含)"
    r"|(?:the |these )?(?:selected |retrieved )?(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten) representative (?:papers|works|studies)"
    r"|(?:provided|retrieved|supplied) (?:snippets|excerpts|passages)",
    re.IGNORECASE,
)
METHOD = re.compile(
    r"系统(?:性)?(?:综述|文献回顾|评价)|元分析|纳入(?:条件|标准)|systematic review|meta-analysis|inclusion criteria",
    re.IGNORECASE,
)
PROCESS = re.compile(
    r"(?:本|当前)(?:写作单元|轮检索|单元(?:将|先|拟|主要介绍)|次检索所获)|根据(?:所给|提供的)(?:材料|片段)|"
    r"(?:this writing unit|in the current retrieval|based on the supplied materials)",
    re.IGNORECASE,
)


def scope_task(context):
    return METHOD.search(
        " ".join(
            str(context.get(k, ""))
            for k in ("title", "requirements", "direction", "current")
        )
    )


def writing_plan(payload, index):
    """仅调整送往正文模型的任务副本，保留用户大纲、检索计划和原文。"""
    if scope_task(payload):
        return payload
    alternative = (
        "Identify a condition that would change the answer and explain why"
        if payload.get("language") == "en"
        else "分析会改变研究问题答案的具体条件或反例"
    )

    def focus(value):
        if not SCOPE.search(value):
            return value
        return "".join(
            alternative if SCOPE.search(part) else part
            for part in re.split(r"([，；。;,])", value)
        )

    chapters = [dict(c, focus=focus(c["focus"])) for c in payload["chapters"]]
    goals = []
    for item in payload["plan"]["goals"]:
        goal = dict(item)
        if "objective" in item:
            goal["objective"] = focus(item["objective"])
        if "topics" in item:
            goal["topics"] = [focus(t) for t in item["topics"]]
        goals.append(goal)
    return dict(
        payload,
        chapters=chapters,
        current=chapters[index],
        goal=goals[index],
        plan=dict(payload["plan"], goals=goals),
    )


def sentences(text):
    for sentence in re.split(r"[。！？\n]|(?<=[.!?])\s+", text):
        clean = re.sub(r"\[\d+\]|\W+", "", sentence.casefold())
        if len(clean) >= 36 and len(set(clean)) >= 14:
            yield sentence, {clean[i : i + 5] for i in range(len(clean) - 4)}


def issues(text, data, done, *, previous=None):
    problems = []
    if PROCESS.search(text) or (SCOPE.search(text) and not scope_task(data)):
        problems.append("去掉选文清单、篇数和节选说明，改为解释具体变量如何改变判断。")
    history = data.get("previous", []) if previous is None else previous
    prior = [
        grams
        for item in [*history, *done]
        for _, grams in sentences(item.get("text", ""))
    ]
    for sentence, grams in sentences(text):
        if any(
            len(grams & other) >= 0.80 * max(len(grams), len(other)) for other in prior
        ):
            problems.append(
                "与已写长句重复，请换用新的分析或反例，勿只改措辞：" + sentence[:130]
            )
            break
        prior.append(grams)
    return problems


def check(result, data, done):
    if problems := issues(result["text"], data, done):
        fail(422, "PROSE_MISMATCH", problems[0])
    return result
