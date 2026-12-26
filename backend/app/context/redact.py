"""Keep secrets out of anything that leaves the machine."""

import re
from fnmatch import fnmatch

# Denied even when the repo tracks them.
DENIED_NAMES = (
    ".env*", "*.env", "*.pem", "*.key", "*.pfx", "*.p12", "*.keystore", "*.jks", "id_rsa*", "id_ed25519*",
    "credentials*", "secrets.*", "*.tfstate*", ".npmrc", ".pypirc", ".netrc",
)  # fmt: skip

_TOKENS = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"
    r"|\b(?:sk|rk|pk)[-_](?:live|test|ant|proj)?[-_]?[A-Za-z0-9_\-]{16,}"
    r"|\bgh[pousr]_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}"
    r"|\bAKIA[0-9A-Z]{16}\b|\bAIza[0-9A-Za-z_\-]{30,}|\bxox[abprs]-[A-Za-z0-9\-]{10,}"
    r"|\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}",
    re.DOTALL,
)
# name = "literal" where the name says it is a secret
_ASSIGNED = re.compile(
    r"""(?i)((?:password|passwd|secret|api[_-]?key|access[_-]?key|token|private[_-]?key)\w*["']?\s*[:=]\s*)(["'])[^"'\n]{6,}\2"""
)
_URL_PASSWORD = re.compile(r"([a-z][a-z0-9+.\-]*://[^/\s:@]+:)[^/\s@]+(@)")


def is_denied(path: str) -> bool:
    return any(fnmatch(part.lower(), pattern) for part in path.replace("\\", "/").split("/") for pattern in DENIED_NAMES)


def redact(text: str) -> str:
    # A private key keeps its line count so later line numbers stay right.
    text = _TOKENS.sub(lambda m: "[REDACTED]" + "\n" * m.group().count("\n"), text)
    text = _ASSIGNED.sub(r"\1\2[REDACTED]\2", text)
    return _URL_PASSWORD.sub(r"\1[REDACTED]\2", text)
