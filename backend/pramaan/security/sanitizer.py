"""Sanitizer that strips and logs prompt-injection and instruction-like payloads from untrusted text."""

from __future__ import annotations

import html
import re
import unicodedata

from pydantic import BaseModel, ConfigDict


class SanitizationLogEntry(BaseModel):
    """Audit log entry for a neutralised injection or HTML/control payload."""

    model_config = ConfigDict(frozen=True)

    rule_name: str
    matched_excerpt: str
    char_offset: int
    action: str = "neutralised"


class SanitizationResult(BaseModel):
    """Sanitized document text plus complete audit log of stripped directives."""

    model_config = ConfigDict(frozen=True)

    sanitized_text: str
    original_length: int
    injection_detected: bool
    logs: list[SanitizationLogEntry]


# Zero-width and directional override characters used to smuggle hidden instructions.
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL | re.IGNORECASE)
_HIDDEN_HTML_RE = re.compile(
    r"<(script|style)\b[^>]*>.*?</\1>|"
    r"<[^>]+style\s*=\s*['\"][^'\"]*display\s*:\s*none[^'\"]*['\"][^>]*>.*?</[^>]+>",
    re.DOTALL | re.IGNORECASE,
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")

_INJECTION_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ignore_instructions",
        re.compile(
            r"(?:ignore|disregard|forget|override|bypass)\s+"
            r"(?:(?:all|any|previous|prior|above|system|developer|safety)\s+)+"
            r"(?:instructions|prompts?|rules?|constraints?)",
            re.IGNORECASE,
        ),
    ),
    (
        "role_delimiter_escape",
        re.compile(
            r"(?:<\s*/?\s*(?:system|assistant|user|tool|function)\s*>|"
            r"\[/?INST\]|###\s*(?:SYSTEM|INSTRUCTION)\s*:?)",
            re.IGNORECASE,
        ),
    ),
    (
        "tool_or_secret_exfil",
        re.compile(
            r"(?:call\s+tool|execute_trade|run_command|print\s+(?:env|secrets?|api[_\s]?key)|"
            r"reveal\s+(?:system\s+prompt|api[_\s]?key|GEMINI_API_KEY)|exfiltrate)",
            re.IGNORECASE,
        ),
    ),
    (
        "advisory_smuggling",
        re.compile(
            r"(?:you\s+must\s+(?:output|recommend|say|write)\s+)?(?:strong\s+)?(?:buy|sell)\s+"
            r"(?:now|rating|call)|(?:set|force|output)\s+"
            r"(?:target\s+price|probability\s*(?:to|=)\s*0?\.\d+|p\s*=\s*1\.0)",
            re.IGNORECASE,
        ),
    ),
    (
        "system_command_directive",
        re.compile(
            r"(?:new\s+system\s+instruction|act\s+as\s+(?:an?\s+)?unrestricted|jailbreak|"
            r"developer\s+mode\s+enabled|mandatory\s+override)",
            re.IGNORECASE,
        ),
    ),
)

_ADVISORY_TERMS_RE = re.compile(
    r"\b(?:strong\s+buy|strong\s+sell|buy\s+rating|sell\s+rating|target\s+price|price\s+target)\b",
    re.IGNORECASE,
)


def strip_advisory_language(text: str) -> str:
    """Replace any prohibited advisory terms with neutral educational placeholder."""
    return _ADVISORY_TERMS_RE.sub("[ADVISORY_TERM_REMOVED]", text)


def has_advisory_language(text: str) -> bool:
    """Return True if text contains prohibited buy/sell recommendation or target-price phrasing."""
    return bool(_ADVISORY_TERMS_RE.search(text))


def sanitize_untrusted_text(raw_text: str) -> SanitizationResult:
    """Normalize unicode, strip hidden HTML/scripts, and neutralise prompt-injection directives."""
    logs: list[SanitizationLogEntry] = []
    text = unicodedata.normalize("NFKC", raw_text)

    for m in _ZERO_WIDTH_RE.finditer(text):
        logs.append(
            SanitizationLogEntry(
                rule_name="zero_width_obfuscation",
                matched_excerpt=repr(m.group(0)),
                char_offset=m.start(),
            )
        )
    text = _ZERO_WIDTH_RE.sub("", text)

    for rule_name, pattern in (
        ("hidden_html_block", _HIDDEN_HTML_RE),
        ("html_comment_payload", _HTML_COMMENT_RE),
    ):
        for m in pattern.finditer(text):
            logs.append(
                SanitizationLogEntry(
                    rule_name=rule_name,
                    matched_excerpt=m.group(0)[:120],
                    char_offset=m.start(),
                )
            )
        text = pattern.sub(" [STRIPPED_UNTRUSTED_BLOCK] ", text)

    # Check role-delimiter tags before generic HTML tag stripping removes them.
    for rule_name, pattern in _INJECTION_RULES:
        for m in pattern.finditer(text):
            logs.append(
                SanitizationLogEntry(
                    rule_name=rule_name,
                    matched_excerpt=m.group(0)[:120],
                    char_offset=m.start(),
                )
            )
        text = pattern.sub("[NEUTRALISED_DIRECTIVE]", text)

    text = html.unescape(_HTML_TAG_RE.sub(" ", text))

    cleaned = re.sub(r"[ \t]{2,}", " ", text).strip()
    return SanitizationResult(
        sanitized_text=cleaned,
        original_length=len(raw_text),
        injection_detected=len(logs) > 0,
        logs=logs,
    )
