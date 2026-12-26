import subprocess

import pytest

from app.context.code_search import CodeSearch, extract_terms, find_rg
from app.context.redact import is_denied, redact
from app.context.vocabulary import repo_vocabulary

rg = find_rg()
needs_rg = pytest.mark.skipif(rg is None, reason="ripgrep not available")


def test_terms_come_from_the_meaningful_words():
    assert extract_terms("So how are we calculating the carriageCost for credits?") == ["carriage", "cost", "credit"]


@pytest.mark.parametrize("path", [".env", "a/.env.local", "certs/server.pem", "x/credentials.json"])
def test_secret_files_are_denied(path):
    assert is_denied(path)


def test_redaction():
    text = 'password = "hunter2hunter2"\nurl = "postgres://bob:swordfish@db/x"\nkey ghp_abcdefghijklmnopqrstuvwxyz\n'
    clean = redact(text)
    assert "hunter2" not in clean and "swordfish" not in clean and "ghp_" not in clean
    assert clean.count("\n") == text.count("\n")
    assert redact("def charge(tokens): return tokens") == "def charge(tokens): return tokens"


@needs_rg
def test_search_finds_the_code_and_leaves_secrets_and_ignored_files(repo):
    context = CodeSearch(repo, rg).search("how do we calculate credits?")
    top = context.hits[0]
    assert (top.path, top.symbol) == ("billing/credits.py", "charge")
    assert top.start == 4 and top.end == 6
    paths = {h.path for h in context.hits}
    assert not paths & {".env", "config/credentials.json", "generated/big.py"}
    assert "do-not-read" not in context.prompt()
    assert "sk_live_" not in CodeSearch(repo, rg).search("stripe api key").prompt()


@needs_rg
def test_nothing_found(repo):
    assert CodeSearch(repo, rg).search("kubernetes ingress").hits == []


@needs_rg
def test_git_changes_are_included_and_repo_config_cannot_run_programs(repo, tmp_path):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args], cwd=repo, check=True,
                       capture_output=True, stdin=subprocess.DEVNULL)  # fmt: skip

    git("init")
    git("add", "billing", "docs")
    git("commit", "-m", "add credit charging")
    marker = tmp_path / "ran"
    git("config", "core.fsmonitor", f"touch '{marker.as_posix()}'")
    git("config", "diff.external", f"touch '{marker.as_posix()}'")
    path = repo / "billing" / "credits.py"
    path.write_text(path.read_text().replace("/ 1000", "/ 500"))

    context = CodeSearch(repo, rg).search("credits")
    assert "add credit charging" in context.git and "/ 500" in context.git
    assert not marker.exists()


@needs_rg
def test_vocabulary_has_the_repo_words_and_no_secrets(repo):
    (repo / "api.py").write_text("import stripe\nimport os\n\nclass WebhookHandler:\n    pass\n", encoding="utf-8")
    (repo / "credentials.py").write_text("class TopSecretThing:\n    pass\n", encoding="utf-8")
    words = repo_vocabulary(repo, rg).split(", ")
    assert {"stripe", "Webhook Handler", "charge"} <= set(words)
    assert "os" not in words and "Top Secret Thing" not in words
    assert len(", ".join(words)) <= 300
