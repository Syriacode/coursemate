"""The login, with a fake GitHub. Each TestClient is one browser, with its own cookies."""

import base64
import io
import json
import logging
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from coursemate.api import create_app
from coursemate.auth import COOKIE, GitHubLogin, login_from_env, pkce_challenge
from coursemate.cli import main
from coursemate.embeddings import FakeEmbedder
from coursemate.ingest import ingest
from coursemate.store import MemoryStore
from coursemate.streaming import FakeStreamer

LOGIN = GitHubLogin(
    client_id="our-id",
    client_secret="our-secret",
    allowed=frozenset({"ada", "grace"}),
    base_url="http://testserver",
    session_secret="signing-key",
)
# the code GitHub hands the browser -> who logged in there
USERS = {"code-ada": "Ada", "code-grace": "grace", "code-mallory": "mallory"}
QUESTION = "What is the late penalty for projects?"
PRIVATE = [
    ("GET", "/api/me"),
    ("POST", "/api/sessions"),
    ("GET", "/api/sessions"),
    ("GET", "/api/sessions/{session_id}"),
    ("POST", "/api/chat"),
]


class FakeGitHub:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.down = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.down:
            raise httpx.ConnectError("no network", request=request)
        if request.url.path == "/login/oauth/access_token":
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            if form["code"] not in USERS or form["client_secret"] != LOGIN.client_secret:
                return httpx.Response(200, json={"error": "bad_verification_code"})
            return httpx.Response(200, json={"access_token": f"gho_{USERS[form['code']]}"})
        assert request.url == "https://api.github.com/user"
        name = request.headers["authorization"].removeprefix("Bearer gho_")
        return httpx.Response(200, json={"login": name})


@pytest.fixture
def github() -> FakeGitHub:
    return FakeGitHub()


@pytest.fixture
def make_app(tmp_path, github):
    path = tmp_path / "syllabus.md"
    path.write_text("# Late work\n\nProjects lose 10% per day late.\n", encoding="utf-8")
    embedder, store = FakeEmbedder(), MemoryStore()
    ingest(path, embedder, store)

    def make(login: GitHubLogin | None = LOGIN, llm: FakeStreamer | None = None):
        return create_app(
            embedder,
            store,
            llm or FakeStreamer(),
            min_score=0.1,
            login=login,
            login_transport=httpx.MockTransport(github),
        )

    return make


def start(browser: TestClient) -> dict[str, str]:
    """Press "log in": the query our server sends the browser to GitHub with."""
    response = browser.get("/auth/login", follow_redirects=False)
    assert response.status_code == 303
    url = urlsplit(response.headers["location"])
    assert (url.netloc, url.path) == ("github.com", "/login/oauth/authorize")
    return {key: values[0] for key, values in parse_qs(url.query).items()}


def callback(browser: TestClient, **query: str) -> str:
    """GitHub sends the browser back; returns where our server sends it next."""
    response = browser.get("/auth/callback", params=query, follow_redirects=False)
    assert response.status_code == 303
    return response.headers["location"]


def log_in(browser: TestClient, code: str = "code-ada") -> str:
    return callback(browser, code=code, state=start(browser)["state"])


def session_data(browser: TestClient) -> dict:
    """What is in the cookie. Anyone holding it can read it; only the server can sign it."""
    return json.loads(base64.b64decode(browser.cookies[COOKIE].split(".")[0]))


def test_log_in_and_log_out(make_app, github):
    browser = TestClient(make_app())

    query = start(browser)
    assert query["client_id"] == "our-id"
    assert query["redirect_uri"] == "http://testserver/auth/callback"
    assert query["code_challenge_method"] == "S256"
    assert "scope" not in query and "our-secret" not in str(query)

    assert callback(browser, code="code-ada", state=query["state"]) == "/"
    assert browser.get("/api/me").json() == {"user": "Ada", "login": True}

    exchange = parse_qs(github.requests[0].content.decode())
    # PKCE: the string sent now hashes to what was sent at the start
    assert pkce_challenge(exchange["code_verifier"][0]) == query["code_challenge"]

    assert browser.post("/auth/logout").status_code == 204
    assert browser.get("/api/me").status_code == 401


def test_the_token_is_not_kept_or_logged(make_app, caplog):
    browser = TestClient(make_app())

    with caplog.at_level(logging.DEBUG):
        log_in(browser)

    assert session_data(browser) == {"user": "Ada"}
    assert "gho_" not in caplog.text


@pytest.mark.parametrize(("method", "path"), PRIVATE)
def test_private_routes_need_a_login(make_app, method, path):
    llm = FakeStreamer([])
    browser = TestClient(make_app(llm=llm))

    body = {"question": QUESTION} if path == "/api/chat" else None
    response = browser.request(method, path.replace("{session_id}", "abc"), json=body)

    assert response.status_code == 401
    assert llm.calls == []


def test_no_api_route_is_missing_from_that_list(make_app):
    routes = {
        (method, route.path)
        for route in make_app().routes
        if isinstance(route, APIRoute) and route.path.startswith("/api/")
        for method in route.methods
    }

    assert routes == set(PRIVATE) | {("GET", "/api/health")}
    assert TestClient(make_app()).get("/api/health").status_code == 200


@pytest.mark.parametrize("state", ["X9", "", "é"])
def test_a_wrong_state_never_contacts_github(make_app, github, state):
    browser = TestClient(make_app())
    start(browser)  # this browser has a login of its own going on

    assert callback(browser, code="code-mallory", state=state) == "/?login=expired"
    assert github.requests == []
    assert browser.get("/api/me").status_code == 401


def test_the_callback_works_once_and_only_in_the_same_browser(make_app, github):
    app = make_app()
    browser, other = TestClient(app), TestClient(app)
    state = start(browser)["state"]

    assert callback(other, code="code-ada", state=state) == "/?login=expired"
    assert github.requests == []

    assert callback(browser, code="code-ada", state=state) == "/"
    contacted = len(github.requests)
    assert callback(browser, code="code-ada", state=state) == "/?login=expired"
    assert len(github.requests) == contacted


def test_someone_not_on_the_list_stays_out(make_app):
    browser = TestClient(make_app())

    assert log_in(browser, "code-mallory") == "/?login=not-allowed"
    assert browser.get("/api/me").status_code == 401


def test_removing_a_name_locks_out_a_valid_cookie(make_app):
    browser = TestClient(make_app())
    log_in(browser)

    stricter = TestClient(make_app(replace(LOGIN, allowed=frozenset({"grace"}))))
    stricter.cookies.update(browser.cookies)

    assert stricter.get("/api/me").status_code == 401


def test_a_bad_code_fails(make_app, github):
    browser = TestClient(make_app())

    assert log_in(browser, "nonsense") == "/?login=failed"
    assert len(github.requests) == 1  # no token, so nobody to ask about
    assert browser.get("/api/me").status_code == 401


def test_github_being_unreachable_fails(make_app, github):
    github.down = True

    assert log_in(TestClient(make_app())) == "/?login=failed"


@pytest.mark.parametrize(
    ("error", "shown"), [("access_denied", "cancelled"), ("application_suspended", "failed")]
)
def test_an_error_from_github(make_app, github, error, shown):
    browser = TestClient(make_app())

    assert callback(browser, error=error, state=start(browser)["state"]) == f"/?login={shown}"
    assert github.requests == []


def test_one_user_cannot_reach_anothers_conversation(make_app):
    llm = FakeStreamer(["Projects lose 10% per day late [1]."])
    app = make_app(llm=llm)
    ada, grace = TestClient(app), TestClient(app)
    log_in(ada, "code-ada")
    log_in(grace, "code-grace")
    events = ada.post("/api/chat", json={"question": QUESTION}).text
    session_id = json.loads(events.split("data: ")[1].split("\n")[0])["session_id"]
    assert [c["session_id"] for c in ada.get("/api/sessions").json()] == [session_id]

    assert grace.get("/api/sessions").json() == []
    assert grace.get(f"/api/sessions/{session_id}").status_code == 404
    again = grace.post("/api/chat", json={"question": QUESTION, "session_id": session_id})
    assert again.status_code == 404
    assert len(llm.calls) == 1
    assert len(ada.get(f"/api/sessions/{session_id}").json()) == 1


def test_a_changed_cookie_is_refused(make_app):
    browser = TestClient(make_app())
    log_in(browser)
    _, timestamp, signature = browser.cookies[COOKIE].split(".")
    forged = base64.b64encode(json.dumps({"user": "grace"}).encode()).decode()

    browser.cookies.clear()
    browser.cookies.set(COOKIE, f"{forged}.{timestamp}.{signature}")

    assert browser.get("/api/me").status_code == 401


@pytest.mark.parametrize(
    ("base_url", "secure"), [("http://testserver", False), ("https://testserver", True)]
)
def test_the_cookie_flags(make_app, base_url, secure):
    browser = TestClient(make_app(replace(LOGIN, base_url=base_url)))

    header = browser.get("/auth/login", follow_redirects=False).headers["set-cookie"].lower()

    assert "httponly" in header and "samesite=lax" in header and "max-age=28800" in header
    assert ("secure" in header) is secure


def test_without_a_login_everybody_is_local(make_app):
    browser = TestClient(make_app(login=None))

    assert browser.get("/api/me").json() == {"user": "local", "login": False}
    assert browser.get("/auth/login", follow_redirects=False).status_code == 404


def test_login_from_env(monkeypatch):
    for name in ("COURSEMATE_BASE_URL", "COURSEMATE_SESSION_SECRET"):
        monkeypatch.delenv(name, raising=False)
    assert login_from_env() is None

    monkeypatch.setenv("GITHUB_CLIENT_ID", "id")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "secret")
    monkeypatch.setenv("COURSEMATE_ALLOWED_USERS", " Ada, grace ,")
    login = login_from_env()

    assert login is not None
    assert login.allowed == {"ada", "grace"}
    assert login.base_url == "http://localhost:8000"
    assert len(login.session_secret) == 64  # made up, because none was set
    assert "secret=" not in repr(login)

    monkeypatch.setenv("COURSEMATE_BASE_URL", "https://course.example/")
    monkeypatch.setenv("COURSEMATE_SESSION_SECRET", "fixed")
    login = login_from_env()

    assert login is not None
    assert (login.base_url, login.session_secret) == ("https://course.example", "fixed")


@pytest.mark.parametrize(
    "missing", ["GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET", "COURSEMATE_ALLOWED_USERS"]
)
def test_a_half_done_setup_is_an_error(monkeypatch, missing):
    for name in ("GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET", "COURSEMATE_ALLOWED_USERS"):
        if name != missing:
            monkeypatch.setenv(name, "x")

    with pytest.raises(ValueError, match=missing):
        login_from_env()


def test_serve_refuses_a_half_done_setup_before_touching_the_database(monkeypatch):
    monkeypatch.setenv("GITHUB_CLIENT_ID", "id")
    stderr = io.StringIO()

    code = main(["--provider", "fake", "serve"], io.StringIO(), stderr)

    assert code == 1
    assert "only partly set up" in stderr.getvalue()
