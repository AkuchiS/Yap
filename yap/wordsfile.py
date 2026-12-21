"""Saved words as a plain text file you can edit ("Edit saved words…").

Yap writes your words, fixes and learned words to one readable file and opens
it in TextEdit. When you save it, Yap reads it back: add a line to add a word,
delete a line to remove it. No restart needed.
"""

from __future__ import annotations

import re

FILE_NAME = "Saved words.txt"

H_WORDS = "[Words: always spell these like this]"
H_FIXES = "[Fixes: what Yap hears -> what to type]"
H_LEARNED = "[Learned automatically: delete a line to make Yap forget it]"

_INTRO = """\
# Yap's saved words. Change anything below, then save (Cmd+S).
# Yap picks up your changes straight away.
#
# - Add a word: put it on its own line under Words.
# - Add a fix: under Fixes, write what Yap mishears, then ->, then the right text.
#     e.g.   post grey sequel -> PostgreSQL
# - Remove anything: delete its line.
# Lines starting with # are notes and are ignored.
"""

_ARROW = re.compile(r"\s*(?:->|=>|→)\s*")


def render(vocabulary, replacements, learned) -> str:
    lines = [_INTRO, H_WORDS]
    lines += [str(w) for w in vocabulary] or ["# (none yet)"]
    lines += ["", H_FIXES]
    lines += [f"{h} -> {w}" for h, w in (replacements or {}).items()] or ["# (none yet)"]
    lines += ["", H_LEARNED]
    lines += [str(w) for w in learned] or ["# (none yet)"]
    return "\n".join(lines) + "\n"


def parse(text: str):
    """Return (vocabulary, replacements, learned) from the edited file."""
    vocab: list[str] = []
    fixes: dict[str, str] = {}
    learned: list[str] = []
    section = None
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            low = line.lower()
            section = ("fixes" if "fix" in low else "learned" if "learn" in low
                       else "words" if "word" in low else None)
            continue
        if section == "fixes":
            parts = _ARROW.split(line, maxsplit=1)
            if len(parts) == 2 and parts[0].strip() and parts[1].strip():
                fixes[parts[0].strip().lower()] = parts[1].strip()
        elif section == "words":
            if line not in vocab:
                vocab.append(line)
        elif section == "learned":
            learned.append(line)
    return vocab, fixes, learned
