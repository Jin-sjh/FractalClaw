"""复用匹配：描述的字符二元组 Jaccard 系数，阈值 0.5（可由调用方传入）。"""

from __future__ import annotations

from typing import Iterable, Optional

DEFAULT_THRESHOLD = 0.5


def bigrams(text: str) -> set[str]:
    cleaned = "".join(ch.lower() for ch in text if not ch.isspace())
    if len(cleaned) < 2:
        return {cleaned} if cleaned else set()
    return {cleaned[i : i + 2] for i in range(len(cleaned) - 1)}


def similarity(a: str, b: str) -> float:
    ga, gb = bigrams(a), bigrams(b)
    if not ga and not gb:
        return 1.0
    union = ga | gb
    return len(ga & gb) / len(union) if union else 0.0


def best_match(
    description: str,
    candidates: Iterable[tuple[str, str]],
    threshold: float = DEFAULT_THRESHOLD,
) -> Optional[str]:
    """candidates 为 (标识, 描述)。返回相似度最高且不低于阈值的标识，否则 None。"""
    best_id: Optional[str] = None
    best_score = threshold
    for candidate_id, candidate_desc in candidates:
        score = similarity(description, candidate_desc)
        if score >= best_score:
            if best_id is None or score > best_score:
                best_id, best_score = candidate_id, score
    return best_id
