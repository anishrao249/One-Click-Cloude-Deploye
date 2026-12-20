"""Removes secrets from text before it is stored in logs or shown in the UI (architecture §11.5)."""
import re

_PATTERNS = [
    (re.compile(r"(AKIA|ASIA)[0-9A-Z]{16}"), "[REDACTED-AWS-KEY-ID]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
     "[REDACTED-PRIVATE-KEY]"),
    (re.compile(r"(?i)\b(password|passwd|secret|token|api[_-]?key)\b(\s*[=:]\s*)(\S+)"), r"\1\2[REDACTED]"),
]


class Redactor:
    def __init__(self, secrets=None):
        # Longest first so a secret containing another secret is fully replaced.
        self.secrets = sorted({s for s in (secrets or []) if s and len(s) >= 4}, key=len, reverse=True)

    def add(self, *secrets: str) -> None:
        self.secrets = sorted(set(self.secrets) | {s for s in secrets if s and len(s) >= 4}, key=len, reverse=True)

    def __call__(self, text: str) -> str:
        if not text:
            return text
        for secret in self.secrets:
            text = text.replace(secret, "[REDACTED]")
        for pattern, repl in _PATTERNS:
            text = pattern.sub(repl, text)
        return text
