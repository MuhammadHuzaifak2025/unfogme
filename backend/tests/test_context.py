import subprocess

import pytest

from app.context.code_search import CodeSearch, SearchTimeout, extract_terms, find_rg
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


@pytest.mark.parametrize(
    "line",
    [
        "DB_PASSWORD=SuperSecret123",
        "export API_KEY=SuperSecret123",
        "      - DB_PASSWORD=SuperSecret123",
        "docker run -e DB_PASSWORD=SuperSecret123 app",
        "+DB_PASSWORD=SuperSecret123",
        "spring.datasource.password=SuperSecret123",
        "password: SuperSecret123",
        "  client_secret: SuperSecret123  # live",
        'password: str = "SuperSecret123"',
        'const apiKey: string | undefined = "SuperSecret123"',
        'password := "SuperSecret123"',
        'os.getenv("JWT_SECRET", "SuperSecret123")',
        'os.environ.get("JWT_SECRET", default="SuperSecret123")',
        'const s = process.env.JWT_SECRET || "SuperSecret123"',
        'secret = os.getenv("JWT_SECRET") or "SuperSecret123"',
        "DB_URL: ${DB_PASSWORD:-SuperSecret123}",
        '"Main": "Server=db;User Id=sa;Password=SuperSecret123;"',
    ],
)
def test_every_way_of_writing_a_secret_is_redacted(line):
    assert "SuperSecret123" not in redact(line)
    assert redact(f"{line}\r\nnext").endswith("\r\nnext")


@pytest.mark.parametrize(
    "line",
    [
        "token = get_token()",
        "password = request.password",
        "password = user_password",
        "        password=password,",
        "  password: string;",
        "    token: str",
        "    api_key: SecretStr",
        "max_tokens: 4096",
        "MAX_TOKENS=4096",
        'api_key = os.environ["API_KEY"]',
        "password: ${DB_PASSWORD}",
        "  token: this.token,",
        "if token == expected_token:",
    ],
)
def test_code_that_only_names_a_secret_is_left_alone(line):
    assert redact(line) == line


@pytest.mark.parametrize(
    "path",
    ["api/appsettings.json", "appsettings.Production.json", "docker-compose.yml", "compose.yaml",
     "src/main/resources/application.properties", "application-prod.yml"],
)  # fmt: skip
def test_configuration_files_are_denied(path):
    assert is_denied(path)


@needs_rg
def test_git_filters_from_the_repo_config_do_not_run(repo, tmp_path):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args],
                       cwd=repo, check=True, capture_output=True, stdin=subprocess.DEVNULL)  # fmt: skip

    git("init")
    git("add", "billing")
    git("commit", "-m", "add credit charging")
    marker = tmp_path / "ran"
    (repo / ".git" / "info").mkdir(exist_ok=True)
    (repo / ".git" / "info" / "attributes").write_text("*.py filter=evil filter=a=b\n*.py filter=a=b\n")
    for driver in ("evil", "a=b"):
        with (repo / ".git" / "config").open("a") as config:
            config.write(f"[filter \"{driver}\"]\n\tclean = touch '{marker.as_posix()}'; cat\n"
                         f"\tprocess = touch '{marker.as_posix()}'\n\trequired = true\n")  # fmt: skip
    path = repo / "billing" / "credits.py"
    path.write_text(path.read_text().replace("/ 1000", "/ 500"))

    assert "/ 500" in CodeSearch(repo, rg).search("credits").git
    assert not marker.exists()


@needs_rg
def test_a_slow_search_is_not_reported_as_no_match(repo, monkeypatch):
    def too_slow(*args, **kwargs):
        raise subprocess.TimeoutExpired(args, 5)

    monkeypatch.setattr(subprocess, "run", too_slow)
    with pytest.raises(SearchTimeout):
        CodeSearch(repo, rg).search("credits")
