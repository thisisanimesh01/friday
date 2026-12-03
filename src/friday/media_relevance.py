"""Media search relevance scoring and ambiguity detection.

Pure, testable helpers used to avoid opening unrelated results (e.g. an
unrelated game when the user asks to play a song) and to ask for
clarification when a request is ambiguous.
"""

import re
from typing import Iterable, Optional

_WORD = re.compile(r"[A-Za-z0-9']+")


def _terms(text: str) -> list[str]:
    return [w.casefold() for w in _WORD.findall(text or "")]


def score_candidate(query: str, title: str) -> float:
    """Return a 0..1 relevance score of ``title`` for ``query``.

    Requires all query terms to appear (coverage), with bonuses for the query
    appearing as a phrase and for the title starting with the query.
    """
    q_terms = _terms(query)
    if not q_terms:
        return 0.0
    t_terms = _terms(title)
    t_set = set(t_terms)
    covered = sum(1 for t in q_terms if t in t_set)
    coverage = covered / len(q_terms)
    if coverage < 1.0:
        return 0.0  # reject unrelated titles that miss any query term
    score = coverage
    q_phrase = " ".join(q_terms)
    t_phrase = " ".join(t_terms)
    if q_phrase and q_phrase in t_phrase:
        score += 0.25
    if t_phrase.startswith(q_phrase):
        score += 0.15
    return min(1.0, score)


def select_media(
    results: Iterable[dict],
    query: str,
    *,
    ambiguity_gap: float = 0.05,
) -> tuple[Optional[str], Optional[str], str]:
    """Pick the best candidate.

    Returns ``(video_id, title, status)`` where status is:
      - ``"ok"``       -> a single clear best candidate
      - ``"ambiguous"``-> multiple comparably relevant candidates
      - ``"none"``     -> nothing relevant
    """
    scored: list[tuple[float, str, str]] = []
    for video in results:
        if not video:
            continue
        vid = video.get("id", "")
        title = video.get("title", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid or ""):
            continue
        s = score_candidate(query, title)
        if s > 0.0:
            scored.append((s, vid, title))
    if not scored:
        return None, None, "none"
    scored.sort(key=lambda item: item[0], reverse=True)
    top = scored[0]
    if len(scored) > 1 and (top[0] - scored[1][0]) <= ambiguity_gap and scored[1][1] != top[1]:
        return None, None, "ambiguous"
    return top[1], top[2], "ok"
