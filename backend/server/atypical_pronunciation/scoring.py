"""Pronunciation scoring: compare a learner transcript to the target phrase."""
from difflib import SequenceMatcher


def _similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return 1.0 if a == b else SequenceMatcher(None, a, b).ratio()


def _entry(native: str, learner: str) -> dict:
    return {
        "native_word": native,
        "learner_word": learner,
        "similarity": round(_similarity(native, learner) * 100, 2),
    }


def compare_transcripts(native_transcript: str, learner_transcript: str) -> dict:
    """Align learner words to target words and score each target word.

    Words are aligned with a sequence diff rather than by index, so a skipped or
    extra word doesn't throw off every word after it.

    Returns ``{"words": [...], "extra_words": [...], "overall_score": float}``
    where ``words`` has one entry per *target* word.
    """
    native = native_transcript.lower().split()
    learner = learner_transcript.lower().split()

    words: list[dict] = []
    extra: list[str] = []

    matcher = SequenceMatcher(None, native, learner, autojunk=False)
    for tag, n1, n2, l1, l2 in matcher.get_opcodes():
        native_block, learner_block = native[n1:n2], learner[l1:l2]
        if tag == "equal":
            words.extend(_entry(w, w) for w in native_block)
        elif tag == "delete":  # target words the learner never said
            words.extend(_entry(w, "") for w in native_block)
        elif tag == "insert":  # words the learner added
            extra.extend(learner_block)
        else:  # replace: pair each target word with its best unused candidate
            remaining = list(learner_block)
            for word in native_block:
                best = max(remaining, key=lambda c: _similarity(word, c), default="")
                if best and _similarity(word, best) > 0:
                    remaining.remove(best)
                    words.append(_entry(word, best))
                else:
                    words.append(_entry(word, ""))
            extra.extend(remaining)

    overall = round(sum(w["similarity"] for w in words) / len(words), 2) if words else 0.0
    return {"words": words, "extra_words": extra, "overall_score": overall}
