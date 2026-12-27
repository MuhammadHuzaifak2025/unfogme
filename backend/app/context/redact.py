"""Keep secrets out of anything that leaves the machine."""

import re
from fnmatch import fnmatch

# Denied even when the repo tracks them.
DENIED_NAMES = (
    ".env*", "*.env", "*.pem", "*.key", "*.pfx", "*.p12", "*.keystore", "*.jks", "id_rsa*", "id_ed25519*",
    "credentials*", "secrets.*", "*.tfstate*", ".npmrc", ".pypirc", ".netrc",
    # Configuration files that usually hold live passwords and keys.
    "appsettings*.json", "local.settings.json", "application*.properties", "application*.yml", "application*.yaml",
    "docker-compose*.yml", "docker-compose*.yaml", "compose.yml", "compose.yaml", "compose.*.yml", "compose.*.yaml",
)  # fmt: skip

_TOKENS = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"
    r"|\b(?:sk|rk|pk)[-_](?:live|test|ant|proj)?[-_]?[A-Za-z0-9_\-]{16,}"
    r"|\bgh[pousr]_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}"
    r"|\bAKIA[0-9A-Z]{16}\b|\bAIza[0-9A-Za-z_\-]{30,}|\bxox[abprs]-[A-Za-z0-9\-]{10,}"
    r"|\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}",
    re.DOTALL,
)
# A name that says its value is a secret. It only starts at a word boundary, which keeps long lines fast.
_NAME = (
    r"(?<![\w.\-])[\w.\-]*"
    r"(?:password|passwd|pwd|passphrase|secret|api[_.\-]?key|access[_.\-]?key|token|private[_.\-]?key)"
    r"[\w.\-]*"
)
# name = "literal", with an optional type between them: password: str = "..."
_ASSIGNED = re.compile(
    rf"""(?i)({_NAME}["']?\]?"""
    r"""(?:[ \t]*:[ \t]*[A-Za-z_][\w.\[\]<>| ,]{0,60}?|[ \t]+[A-Za-z_*\[\]][\w.*\[\]]*(?=[ \t]*=))?"""
    r"""[ \t]*(?::=|=>|==|!=|[:=])[ \t]*[rbuf]{0,2})(["'])[^"'\n]{6,}\2"""
)
# getenv("NAME", "default")
_ENV_DEFAULT = re.compile(
    rf"""(?i)((?:getenv|environ\.get|env|config|get|GetEnvironmentVariable)\w*\(\s*["']{_NAME}["']"""
    r"""[ \t]*,\s*(?:default[ \t]*=[ \t]*)?)(["'])[^"'\n]{4,}\2"""
)
# process.env.NAME || "default", os.getenv("NAME") or "default", Config["Name"] ?? "default"
_FALLBACK = re.compile(rf"""(?i)({_NAME}[^\n]{{0,80}}?(?:\|\||\?\?|\?:|\bor\b)[ \t]*)(["'])[^"'\n]{{4,}}\2""")
# ${NAME:-default} in shell and compose files, ${name:default} in Spring
_PLACEHOLDER = re.compile(rf"(?i)(\$\{{{_NAME}:[-=]?)[^}}\n]+(\}})")
# Server=db;User Id=sa;Password=...;
_CONNECTION = re.compile(r"""(?i)(;[ \t]*(?:password|pwd)[ \t]*=[ \t]*)[^;"'\n\[()]+(?=[;"']|$)""", re.MULTILINE)
# Unquoted: a whole line of an env, YAML, ini or properties file, possibly inside a diff...
_LINE = re.compile(
    rf"""(?im)^(?P<head>[+\- \t]*(?:(?:export|env|arg|set)[ \t]+)?(?P<name>{_NAME})(?P<sep>[ \t]*[:=][ \t]*))"""
    r"""(?P<value>[^\s"']+)(?=[ \t]*(?:[ \t]#.*)?\r?$)"""
)
# ...or NAME=value in the middle of a command, such as docker run -e DB_PASSWORD=...
_ENV_INLINE = re.compile(
    r"""(?<![\w.\-])(?P<head>(?P<name>[A-Z0-9_]*(?:PASSWORD|PASSWD|SECRET|API_?KEY|ACCESS_KEY|TOKEN|PRIVATE_KEY)"""
    r"""[A-Z0-9_]*)(?P<sep>=))(?P<value>[^\s"']+)"""
)
_URL_PASSWORD = re.compile(r"([a-z][a-z0-9+.\-]*://[^/\s:@]+:)[^/\s@]+(@)")

_NOT_VALUES = set("true false null none nil undefined str string int number bool boolean bytes any required".split())


def _unquoted(match: re.Match) -> str:
    """Redact a value written without quotes, unless it reads like code or a reference to somewhere else."""
    name, sep, value = match["name"].lower(), match["sep"], match["value"]
    keep = match.group()
    if len(value) < 4 or value[0] in "$%<>{[(*&|" or value.lower().rstrip(",;") in _NOT_VALUES:
        return keep
    if re.match(r"[\w.]+[(\[]", value) or ("token" in name and value.isdigit()):
        return keep  # a call, an index, or a count such as max_tokens
    if sep != "=":  # `=` without spaces is how env and properties files are written
        if value[-1] in ",;{(:" or re.fullmatch(r"[A-Za-z_]\w*(\??\.\w+)+", value):
            return keep
        code = r"[A-Za-z_.]+" if "=" in sep else r"(?:[A-Z][a-z]+)+|[A-Z][A-Z_]*"  # a variable, or a type
        if re.fullmatch(code, value):
            return keep
    elif value[-1] in ",;":
        return keep  # a keyword argument in code
    return f"{match['head']}[REDACTED]"


def is_denied(path: str) -> bool:
    return any(fnmatch(part.lower(), pattern) for part in path.replace("\\", "/").split("/") for pattern in DENIED_NAMES)


def redact(text: str) -> str:
    # A private key keeps its line count so later line numbers stay right.
    text = _TOKENS.sub(lambda m: "[REDACTED]" + "\n" * m.group().count("\n"), text)
    for pattern in (_ASSIGNED, _ENV_DEFAULT, _FALLBACK):
        text = pattern.sub(r"\1\2[REDACTED]\2", text)
    text = _PLACEHOLDER.sub(r"\1[REDACTED]\2", text)
    text = _CONNECTION.sub(r"\1[REDACTED]", text)
    text = _LINE.sub(_unquoted, text)
    text = _ENV_INLINE.sub(_unquoted, text)
    return _URL_PASSWORD.sub(r"\1[REDACTED]\2", text)
