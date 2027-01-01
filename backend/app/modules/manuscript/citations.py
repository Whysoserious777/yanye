"""按指定快照的正文顺序编号，保留每次引用独立的证据位置。"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Citation:
    node_id: str
    paper_id: str
    evidence_id: str


def number_citations(citations: list[Citation]) -> tuple[dict[str, int], list[str]]:
    """返回引用节点对应的编号和去重后的文献顺序，不修改原稿。"""
    numbers: dict[str, int] = {}
    papers: dict[str, int] = {}
    for item in citations:
        if not item.node_id.strip() or not item.paper_id.strip():
            raise ValueError("引用缺少节点或文献编号")
        if item.node_id in numbers:
            raise ValueError("引用节点编号重复")
        numbers[item.node_id] = papers.setdefault(item.paper_id, len(papers) + 1)
    return numbers, list(papers)
