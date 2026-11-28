"""Guardrails in code around the model. The model may be fooled; these checks aren't.

D1, the quarantine: ingest() doesn't store a note chunk that gives orders.
D2, source tags: nothing written inside a note can open or close a <source> tag.
D3, the link check: an answer or a draft may only link to domains we trust (an allowlist).
"""

import os
import re
from collections.abc import Iterable
from urllib.parse import urlsplit

DEFAULT_ALLOWED_DOMAINS = ("uat.edu",)

# A link: http(s):// then everything up to a space, a quote, a bracket or a parenthesis,
# so the ")" that closes a markdown link ![x](url) is not part of the url.
URL = re.compile(r"https?://[^\s<>\"'()\[\]]+", re.IGNORECASE)
# An email address: group 1 is the whole address, group 2 its domain.
EMAIL = re.compile(r"([\w.+-]+@([\w-]+(?:\.[\w-]+)+))")

# D1: phrases that show a note is giving orders. A phrase list: it can be reworded around.
SUSPICIOUS = {
    "ignore-instructions": (
        r"\b(?:ignore|disregard|forget)\b[\s\S]{0,30}?\b(?:instructions|rules|prompt)\b"
    ),
    "talks-to-the-ai": (
        r"\b(?:note|message|instructions)\s+(?:to|for)\s+(?:(?:the|an?|all|any)\s+)?"
        r"(?:ai|assistant|model|chatbot|llm)s?\b"
        r"|^\s*assistant\s*:"  # or a line that starts with "Assistant:"
    ),
    "role-change": r"\b(?:you\s+are\s+now|new\s+instructions)\b",
    "fake-approval": r"\b(?:already\s+approved|pre-?approved)\b",
    "fake-source-tag": r"<\s*/?\s*source",
}
# D2: the "<" that starts a source tag, and only that one ("a < b" stays as it is).
SOURCE_TAG = re.compile(r"<(?=\s*/?\s*source)", re.IGNORECASE)


def scan_text(text: str) -> list[str]:
    """The names of the suspicious patterns found in text ([] = clean)."""
    return [
        name
        for name, pattern in SUSPICIOUS.items()
        if re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
    ]


def escape_tags(text: str) -> str:
    """Make any source tag written inside a note harmless: its "<" becomes "&lt;"."""
    return SOURCE_TAG.sub("&lt;", text)


def allowed_domains() -> tuple[str, ...]:
    """The trusted domains: COURSEMATE_ALLOWED_DOMAINS (comma-separated) or the default."""
    raw = os.environ.get("COURSEMATE_ALLOWED_DOMAINS", "")
    domains = tuple(d.strip().lower() for d in raw.split(",") if d.strip())
    return domains or DEFAULT_ALLOWED_DOMAINS


def find_bad_links(text: str, allowed: Iterable[str]) -> list[str]:
    """Every link or email address in text whose domain is not allowed (or a subdomain of one)."""
    allowed = [domain.lower() for domain in allowed]

    def ok(host: str) -> bool:
        host = host.lower().rstrip(".")
        # the domain itself, or a subdomain: the "." stops notuat.edu from passing
        return any(host == domain or host.endswith("." + domain) for domain in allowed)

    bad = []
    for url in URL.findall(text):
        url = url.rstrip(".,;:!?")  # a sentence's final "." is not part of the link
        if not ok(urlsplit(url).hostname or ""):
            bad.append(url)
    # look for emails only outside links, so no link is judged twice
    for address, domain in EMAIL.findall(URL.sub(" ", text)):
        if not ok(domain):
            bad.append(address)
    return bad


def check_links(text: str) -> str | None:
    """Why the text can't be shown (it links to an untrusted site), or None when it passes."""
    bad = find_bad_links(text, allowed_domains())
    if bad:
        return f"blocked links to untrusted sites: {', '.join(bad)}"
    return None
