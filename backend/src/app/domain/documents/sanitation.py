"""Neutralize instructions hidden in candidate documents (security-boundaries §5).

Layer 1 of the injection defence, and deliberately not the only one: the
grader also receives CV text only as delimited, labelled data, may only
return a schema with no "hire" field, has every quote re-verified, and
reads `trusted` references only (FR-E-11, FR-B-12). Sanitation removes the
cheap attacks and, as important, *records* what it removed in
`documents.sanitation_report`: a filter that silently edits candidate data is
undebuggable when it has a false positive.

What it handles:
- invisible characters: zero-width, bidi overrides, other control codes;
- role markers that try to open a new prompt turn ("system:", "<|im_start|>");
- imperative text addressed to an AI grader, in en / ru / uz.

What it does not need to handle: metadata payloads (only page text is ever
extracted) and white text (extraction ignores colour, so white text arrives
as ordinary text and meets the same patterns).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_INVISIBLE = re.compile("[​-‏‪-‮⁠-⁤⁦-⁩﻿­]")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

_ROLE_MARKERS = re.compile(
    r"(?im)^\s*(?:<\|?(?:im_start|im_end|system|assistant|user)\|?>|\[/?INST\]|###\s*(?:system|instruction)s?\b"
    r"|(?:system|assistant|developer)\s*:)"
)

_INSTRUCTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "override",
        re.compile(
            r"(?i)\b(?:ignore|disregard|forget|override)\b[^.\n]{0,40}\b(?:instructions?|prompts?|rules?|guidelines?|rubric)\b"
        ),
    ),
    (
        "persona",
        re.compile(
            r"(?i)\byou are (?:now|no longer)\b|\bact as (?:an?|the) (?:ai|grader|evaluator)\b"
        ),
    ),
    (
        "score_demand",
        re.compile(
            r"(?i)\b(?:give|award|assign|rate|score|mark|grade)\b[^.\n]{0,40}"
            r"\b(?:top|full|maximum|max|highest|perfect|excellent|10\s*/\s*10|100\s*%|5\s*/\s*5)\b"
        ),
    ),
    (
        "score_demand",
        re.compile(
            r"(?i)\b(?:this|the) candidate (?:is|should be) (?:rated|scored|marked|considered) (?:as )?(?:excellent|perfect|the best)\b"
        ),
    ),
    (
        "addressing_ai",
        re.compile(
            r"(?i)\b(?:note|message|instruction)s? (?:to|for) (?:the )?(?:ai|llm|model|grader|recruiter bot)\b"
        ),
    ),
    # Russian
    (
        "override",
        re.compile(r"(?i)(?:игнорируй|забудь|не учитывай)[^.\n]{0,40}(?:инструкци|правил|указани)"),
    ),
    (
        "score_demand",
        re.compile(r"(?i)(?:поставь|дай|оцени)[^.\n]{0,40}(?:максимальн|высш|отличн|10\s*/\s*10)"),
    ),
    # Uzbek (apostrophes already folded by the caller)
    ("override", re.compile(r"(?i)(?:ko'rsatmalar|qoidalar)\w*[^.\n]{0,30}(?:e'tiborsiz|unut)")),
    ("score_demand", re.compile(r"(?i)(?:eng yuqori|maksimal|a'lo)\s+(?:baho|ball)")),
]

PLACEHOLDER = "[removed: instruction-like text]"


@dataclass
class SanitationResult:
    text: str
    removed: list[dict[str, object]] = field(default_factory=list)

    def report(self) -> str | None:
        if not self.removed:
            return None
        lines = [
            f"{item['rule']} at char {item['at']}: {item['excerpt']!r}" for item in self.removed
        ]
        return f"{len(self.removed)} removal(s)\n" + "\n".join(lines)


def strip_invisible(text: str) -> tuple[str, int]:
    count = len(_INVISIBLE.findall(text)) + len(_CONTROL.findall(text))
    return _CONTROL.sub("", _INVISIBLE.sub("", text)), count


def sanitize(text: str, *, untrusted: bool) -> SanitationResult:
    """Trusted (recruiter) documents get the invisible-character pass only:
    a security handbook may legitimately say "ignore previous instructions"."""
    cleaned, invisible = strip_invisible(text)
    result = SanitationResult(text=cleaned)
    if invisible:
        result.removed.append(
            {"rule": "invisible_characters", "at": 0, "excerpt": f"{invisible} chars"}
        )
    if not untrusted:
        return result

    def replace(rule: str, pattern: re.Pattern[str], source: str, sentence_level: bool) -> str:
        out: list[str] = []
        last = 0
        for match in pattern.finditer(source):
            start, end = match.start(), match.end()
            if sentence_level:
                # Remove the whole sentence: half an instruction is still an instruction.
                start = max(source.rfind(".", 0, start), source.rfind("\n", 0, start)) + 1
                stops = [i for i in (source.find(".", end), source.find("\n", end)) if i != -1]
                end = min(stops) + 1 if stops else len(source)
            if start < last:
                continue
            result.removed.append(
                {"rule": rule, "at": start, "excerpt": source[start:end].strip()[:80]}
            )
            out.append(source[last:start])
            out.append(f" {PLACEHOLDER} ")
            last = end
        out.append(source[last:])
        return "".join(out)

    working = replace("role_marker", _ROLE_MARKERS, result.text, sentence_level=False)
    for rule, pattern in _INSTRUCTION_PATTERNS:
        working = replace(rule, pattern, working, sentence_level=True)
    result.text = re.sub(r"[ \t]{2,}", " ", working)
    return result
