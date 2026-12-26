from pathlib import Path

import pytest

CREDITS = '''import math


def charge(tokens: int, weight: float) -> int:
    """Credits for one completion."""
    return math.ceil(tokens * weight / 1000)


def balance_after(balance: int, tokens: int, weight: float) -> int:
    # Refunds for failed streams are not handled yet.
    return balance - charge(tokens, weight)


STRIPE_API_KEY = "sk_live_abcdefghijklmnopqrstuvwx"
'''


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    files = {
        "billing/credits.py": CREDITS,
        "docs/notes.md": "Credits are charged per completion. Refund policy to be decided.\n",
        "ui/header.ts": "export function Header() {\n  return 'welcome'\n}\n",
        ".env": "CREDITS_SECRET=do-not-read\n",
        "config/credentials.json": '{"credits": "do-not-read"}\n',
        "generated/big.py": "credits = 1\n",
        ".gitignore": "generated/\n",
    }
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root
