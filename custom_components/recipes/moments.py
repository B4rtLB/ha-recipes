"""Where in the video a step is explained, pure Python (tested in dev/test_parser.py).

Speech-to-text gives plain text without times. What is known is when each piece of sound started and
ended and how loud it was, so a word's time is estimated from its place in the text, counted over the
moments with sound only (`word_times`). The AI never gives a time: it copies the words with which a step
starts and ends (`said`), and those are looked up in the transcript (`place`). Words that aren't there
give no clip.
"""

from __future__ import annotations

from bisect import bisect_right
from difflib import SequenceMatcher
import re
from typing import Any

LEAD = 2.0  # seconds earlier than estimated: better a moment too early than too late
TAIL = 1.0
SHORTEST = 4.0
QUOTE_WORDS = 12


def word_times(text: str, start: float, end: float, levels: list[float]) -> list[float]:
    """When each word of ``text`` (split on spaces) is said, for speech between ``start`` and ``end``.

    ``levels`` is the loudness over that stretch, in equal steps. Quiet moments take no words.
    """
    words = text.split()
    if not words:
        return []
    ranked = sorted(levels)
    low = ranked[len(ranked) // 10] if ranked else 0
    high = ranked[len(ranked) * 9 // 10] if ranked else 0
    if high - low < 0.3 * high:  # equally loud all along (music): no telling where the pauses are
        levels = []
    # a little weight for silence keeps the time running (and is all there is without loudness)
    weights = [1.0 if level > low + 0.2 * (high - low) else 0.001 for level in levels] or [1.0]
    sums = [0.0]
    for weight in weights:
        sums.append(sums[-1] + weight)
    total = sum(len(word) + 1 for word in words)
    times, before = [], 0
    for word in words:
        at = before / total * sums[-1]
        k = min(bisect_right(sums, at) - 1, len(weights) - 1)
        part = (at - sums[k]) / weights[k]
        if weights[k] < 1 and 1.0 in weights[k:]:  # nobody starts a word in a silence: where the sound is back
            k, part = weights.index(1.0, k), 0.0
        times.append(round(start + (k + part) / len(weights) * (end - start), 1))
        before += len(word) + 1
    return times


def _bare(word: str) -> str:
    return re.sub(r"[\W_]+", "", word.casefold())


def _find(quote: list[str], words: list[str], after: int) -> int | None:
    """Where ``quote`` is in ``words``: the first place from ``after`` on, else the first of all."""
    size = len(quote)
    if size < 2 or size > len(words):
        return None
    places = [i for i in range(len(words) - size + 1) if words[i:i + size] == quote]
    if size == 2 and len(places) > 1:
        return None  # "the sauce" can be anywhere
    if not places and size >= 4:  # a word copied differently
        scored = [
            (SequenceMatcher(None, quote, words[i:i + size], autojunk=False).ratio(), i)
            for i in range(len(words) - size + 1) if len(set(quote) & set(words[i:i + size])) * 2 >= size
        ]
        best = max((score for score, _ in scored), default=0)
        places = [i for score, i in scored if score == best and score >= 0.75]
    return next((i for i in places if i >= after), places[0] if places else None)


def _in_order(found: list[tuple[int, int, int | None]]) -> list[tuple[int, int, int | None]]:
    """The longest run of steps whose places in the video follow the order of the recipe."""
    runs: list[list[tuple[int, int, int | None]]] = []
    for item in found:
        best = max((run for run in runs if run[-1][1] <= item[1]), key=len, default=[])
        runs.append([*best, item])
    return max(runs, key=len, default=[])


def place(steps: list[dict[str, Any]], transcript: str | None, times: list[float] | None, duration: float | None) -> None:
    """Turn each step's ``said`` ({"from", "to"}, the transcript's own words) into ``clip`` ({"start", "end"}, seconds).

    ``said`` is always taken off. No clip when the words aren't in the transcript, or when the step
    would be out of order in the video.
    """
    quotes = [step.pop("said", None) for step in steps]
    said = (transcript or "").split()
    if not times or len(times) != len(said):
        return
    known = [(bare, time) for word, time in zip(said, times) if (bare := _bare(word))]
    words = [word for word, _ in known]
    last = duration or times[-1] + SHORTEST

    def read(quote: Any, key: str) -> list[str]:
        text = quote.get(key) if isinstance(quote, dict) else None
        return [b for w in text.split() if (b := _bare(w))] if isinstance(text, str) else []

    found, after = [], 0
    for index, quote in enumerate(quotes):
        first = _find(read(quote, "from")[:QUOTE_WORDS], words, after)
        if first is None:
            continue
        closing = read(quote, "to")[-QUOTE_WORDS:]
        stop = _find(closing, words, first)
        found.append((index, first, stop + len(closing) if stop is not None and stop >= first else None))
        after = first + 1

    kept = _in_order(found)
    for index, first, stop in kept:
        at = known[first][1]
        following = min((known[i][1] for _, i, _ in kept if known[i][1] > at + 1), default=last)
        end = following
        if stop is not None:
            end = min(known[stop][1] if stop < len(known) else last, following) + TAIL
        start = max(0.0, at - LEAD)
        end = min(max(end, start + SHORTEST), last)
        if end - start >= 1:
            steps[index]["clip"] = {"start": round(start, 1), "end": round(end, 1)}
