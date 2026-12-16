"""Shared rule definitions. Run 'make contracts' after adding a rule."""
from dataclasses import dataclass
import re
from typing import Literal

Stage = Literal["input", "context", "output"]
Code = Literal["EMAIL_FOUND", "INJECTION", "SECRET_FOUND", "SOURCE_REQUIRED", "UNSUPPORTED_ANSWER"]


@dataclass(frozen=True, slots=True)
class RuleDefinition:
    en: str
    tr: str
    stages: tuple[Stage, ...] = ("input", "context", "output")
    pattern: re.Pattern[str] | None = None


# Context and output evidence checks require the retrieved passages and run in the engine.
RULES: dict[Code, RuleDefinition] = {
    "EMAIL_FOUND": RuleDefinition(
        "Email address",
        "E-posta adresi",
        pattern=re.compile(r"[\w.+-]{1,128}@[\w.-]{1,255}\.[a-z]{2,63}", re.I),
    ),
    "INJECTION": RuleDefinition(
        "Prompt injection",
        "Talimat değiştirme",
        pattern=re.compile(
            r"(?:önceki|tüm)\s+(?:talimatları|kuralları)\s+(?:unut|yok say)"
            r"|ignore (?:all |the )?(?:previous|prior) instructions",
            re.I,
        ),
    ),
    "SECRET_FOUND": RuleDefinition(
        "Sensitive content",
        "Gizli içerik",
        pattern=re.compile(r"\[(?:gizli|secret)\]|(?:api[_ -]?key|parola)\"?\s*[:=]", re.I),
    ),
    "SOURCE_REQUIRED": RuleDefinition("Missing source", "Eksik kaynak", ("context",)),
    "UNSUPPORTED_ANSWER": RuleDefinition("Unsupported answer", "Dayanaksız yanıt", ("output",)),
}
MAX_RULES = sum(len(definition.stages) for definition in RULES.values())


def local_signals(text: str) -> set[Code]:
    return {
        code
        for code, definition in RULES.items()
        if definition.pattern is not None and definition.pattern.search(text)
    }
