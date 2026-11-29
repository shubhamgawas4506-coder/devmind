import heapq
import re
from collections import Counter
from math import log

STOP = set(
    "a an the is are was were in on of to for and or "
    "what how why where which can you me my this that "
    "please explain show tell about does do it code repository".split()
)


def tokens(text):
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    return [
        word
        for word in re.findall(r"[a-z0-9]+", text.lower())
        if word not in STOP and len(word) > 1
    ]


def retrieve(question, sources):
    query = set(tokens(question))
    chunks = []
    frequencies = Counter()

    for path, content in sources:
        lines = content.splitlines()

        for start in range(0, len(lines), 24):
            excerpt = "\n".join(lines[start : start + 32])[:2400]
            words = Counter(tokens(path + " " + excerpt))

            if not words:
                continue

            frequencies.update(words.keys())
            chunks.append(
                (path, start + 1, min(start + 32, len(lines)), excerpt, words)
            )

    if not chunks or not query:
        return []

    average = sum(sum(c[4].values()) for c in chunks) / len(chunks)
    ranked = []

    for index, chunk in enumerate(chunks):
        path, start, end, excerpt, words = chunk
        length = sum(words.values())
        score = 0.0

        for term in query:
            count = words[term]

            if count:
                df = frequencies[term]
                weight = log(1 + (len(chunks) - df + 0.5) / (df + 0.5))
                score += (
                    weight
                    * count
                    * 2.2
                    / (count + 1.2 * (0.25 + 0.75 * length / average))
                )

        if score > 0:
            ranked.append((score, index))

    result = []

    for score, index in heapq.nlargest(5, ranked):
        path, start, end, excerpt, _ = chunks[index]

        result.append(
            {
                "path": path,
                "start_line": start,
                "end_line": end,
                "excerpt": excerpt,
                "score": round(score, 3),
            }
        )

    return result
