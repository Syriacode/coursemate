import io
import json
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from coursemate.agent_tools import Outbox
from coursemate.cache import CachedStreamer
from coursemate.cli import build_parser, main, make_embedder
from coursemate.embeddings import BedrockEmbedder, FakeEmbedder
from coursemate.llm import FakeClient, ToolCall
from coursemate.tracing import tracer
from tests.conftest import TEST_DB, require_db

SAMPLE = Path(__file__).parents[1] / "notes" / "sample"
GOLDEN = Path(__file__).parents[1] / "evals" / "retrieval_golden.jsonl"


def run(*args):
    stdout = io.StringIO()
    stderr = io.StringIO()
    code = main(list(args), stdout, stderr)
    return code, stdout.getvalue(), stderr.getvalue()


@pytest.fixture
def cli_table():
    require_db()
    table = f"cli_{uuid.uuid4().hex[:8]}"
    yield table
    with psycopg.connect(TEST_DB, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP TABLE IF EXISTS {t}").format(t=sql.Identifier(table)))
        conn.execute("DELETE FROM index_meta WHERE table_name = %s", (table,))


def fake_args(table):
    return ["--provider", "fake", "--db-url", TEST_DB, "--table", table]


def bench(log, *flags):
    return run(
        "--provider", "fake", "--span-log", str(log),
        "bench", str(SAMPLE), "--golden", str(GOLDEN),
        "-n", "3", "--repeat", "2", "--min-score", "0.1", *flags,
    )  # fmt: skip


def bench_sources(out):
    """The cached/model column of each answer line."""
    return [line.split()[5] for line in out.splitlines() if line.startswith("round ")]


def test_bench_then_stats_with_the_fake_model(tmp_path):
    log = tmp_path / "spans.jsonl"

    code, out, err = bench(log)

    assert code == 0, err
    assert f"tracing: span log {log}" in err
    assert "3 questions x 2" in out
    assert bench_sources(out) == ["model"] * 3 + ["cached"] * 3
    assert "round 2  q01" in out
    assert f"spans written to {log.as_posix()}" in out

    page = tmp_path / "dashboard.html"
    code, out, err = run(
        "stats", str(log), "--max-p95-ms", "60000", "--max-cost-usd", "0", "--html", str(page)
    )

    assert code == 0, out + err
    assert "answers: 6   found: 6   cached: 3 (50% hit rate)" in out
    assert "OVER" not in out
    assert page.exists()


def test_bench_with_a_zero_ttl_never_hits(tmp_path):
    code, out, err = bench(tmp_path / "spans.jsonl", "--cache-ttl", "0")

    assert code == 0, err
    assert bench_sources(out) == ["model"] * 6


def test_stats_over_budget_exits_1(tmp_path):
    log = tmp_path / "spans.jsonl"
    code, _, err = bench(log)
    assert code == 0, err

    # a cost budget, not a latency one: Windows clocks can record every fake answer as 0 ms.
    # The fake model costs $0, which is always over a budget of -1.
    code, out, _ = run("stats", str(log), "--max-cost-usd", "-1")

    assert code == 1
    assert "cost per answer $0.000000 > $-1.000000  OVER" in out


def test_stats_on_a_missing_log_is_a_clear_error(tmp_path):
    code, _, err = run("stats", str(tmp_path / "no-such.jsonl"))

    assert code == 1
    assert "error:" in err


def test_bad_usage_returns_2():
    code, _, err = run("explode")

    assert code == 2
    assert "invalid choice" in err


def test_unreachable_database_is_a_clear_error():
    code, _, err = run(
        "--provider", "fake", "--db-url", "postgresql://x:y@localhost:1/none", "search", "q"
    )

    assert code == 1
    assert "docker compose up -d" in err


@pytest.mark.db
def test_ingest_then_search_with_fake_models(cli_table):
    code, out, _ = run(*fake_args(cli_table), "ingest", str(SAMPLE), "--reset")

    assert code == 0
    assert "ingested 8 files" in out
    assert "syllabus.md" in out

    code, out, _ = run(*fake_args(cli_table), "search", "late work grace days", "-k", "2")

    assert code == 0
    assert out.splitlines()[0].split()[1] == "syllabus.md"

    code, _, err = run(
        "--provider", "ollama", "--db-url", TEST_DB, "--table", cli_table, "search", "x"
    )

    assert code == 1
    assert "--reset" in err


@pytest.mark.db
def test_search_puts_the_lab_4_section_first_in_every_mode(cli_table):
    code, _, _ = run(*fake_args(cli_table), "ingest", str(SAMPLE), "--reset")
    assert code == 0

    for mode in ("vector", "keyword", "hybrid"):
        code, out, _ = run(
            *fake_args(cli_table), "search", "When is Lab 4 due?", "-k", "3", "--mode", mode
        )

        first_line = out.splitlines()[0]
        assert code == 0, mode
        assert "lecture-02-hash-tables.md" in first_line, mode
        assert first_line.endswith("> Lab 4"), mode


@pytest.mark.db
def test_ask_with_fake_models(cli_table):
    code, _, _ = run(*fake_args(cli_table), "ingest", str(SAMPLE), "--reset")
    assert code == 0

    code, out, err = run(
        *fake_args(cli_table), "ask", "What is the late work policy?", "--min-score", "0.1"
    )

    assert code == 0
    assert "Fake provider: no model was called." in out
    assert "[1] syllabus.md" in out
    assert "tokens: 100 in, 20 out" in err


def test_serve_with_a_hosted_llm_and_no_key_is_a_clear_error(monkeypatch):
    # "openai" now has a streamer, but its default URL is a hosted API that costs money, so
    # without a key it refuses. The check runs before the database is touched: no Postgres needed.
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)

    code, _, err = run("--provider", "fake", "serve", "--llm", "openai")

    assert code == 1
    assert "costs money" in err
    assert "tracing: off" in err


def test_serve_shuts_tracing_down_when_it_fails_early(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    log = tmp_path / "spans.jsonl"

    code, _, err = run("--provider", "fake", "--span-log", str(log), "serve", "--llm", "openai")

    assert code == 1
    assert f"tracing: span log {log}" in err
    assert not tracer().start_span("x").is_recording()


def test_embedder_flag_beats_provider(monkeypatch):
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "test-key")  # building it sends nothing
    for name in ("COURSEMATE_EMBEDDER", "COURSEMATE_EMBED_MODEL", "COURSEMATE_EMBED_DIM"):
        monkeypatch.delenv(name, raising=False)
    args = build_parser().parse_args(["--provider", "fake", "--embedder", "bedrock", "serve"])

    embedder = make_embedder(args)

    assert isinstance(embedder, BedrockEmbedder)
    assert (embedder.model, embedder.dim) == ("amazon.titan-embed-text-v2:0", 512)


def test_bedrock_without_a_key_exits_1(monkeypatch):
    monkeypatch.delenv("AWS_BEARER_TOKEN_BEDROCK", raising=False)

    code, _, err = run(
        "--provider", "fake", "--embedder", "bedrock", "eval-retrieval", str(SAMPLE), str(GOLDEN)
    )

    assert code == 1
    assert err.startswith("error: ")
    assert "bills every request" in err


def test_span_log_defaults_to_the_environment_variable(monkeypatch):
    assert build_parser().parse_args(["serve"]).span_log is None

    monkeypatch.setenv("COURSEMATE_SPAN_LOG", "logs/spans.jsonl")

    assert build_parser().parse_args(["serve"]).span_log == Path("logs/spans.jsonl")
    chosen = build_parser().parse_args(["--span-log", "other.jsonl", "serve"])
    assert chosen.span_log == Path("other.jsonl")


@pytest.mark.db
@pytest.mark.parametrize(("flags", "ttl"), [([], 3600), (["--cache-ttl", "0"], None)])
def test_serve_caches_unless_the_ttl_is_zero(cli_table, monkeypatch, flags, ttl):
    code, _, _ = run(*fake_args(cli_table), "ingest", str(SAMPLE), "--reset")
    assert code == 0
    models = []

    def fake_create_app(embedder, store, llm, **kwargs):
        models.append(llm)

    monkeypatch.setattr("coursemate.cli.create_app", fake_create_app)
    monkeypatch.setattr("uvicorn.run", lambda app, host, port: None)

    code, _, err = run(*fake_args(cli_table), "serve", *flags)

    assert code == 0, err
    [llm] = models
    if ttl is None:
        assert not isinstance(llm, CachedStreamer)
    else:
        assert isinstance(llm, CachedStreamer) and llm.cache.ttl_s == ttl


@pytest.mark.db
def test_serve_traces_while_the_server_runs(cli_table, tmp_path, monkeypatch):
    code, _, _ = run(*fake_args(cli_table), "ingest", str(SAMPLE), "--reset")
    assert code == 0
    log = tmp_path / "spans.jsonl"

    def fake_run(app, host, port):
        tracer().start_span("while-serving").end()

    monkeypatch.setattr("uvicorn.run", fake_run)

    code, _, err = run(*fake_args(cli_table), "--span-log", str(log), "serve")

    assert code == 0, err
    assert f"tracing: span log {log}" in err
    # the span reached the file, so shutdown flushed the batch; and tracing is off again
    assert json.loads(log.read_text(encoding="utf-8"))["name"] == "while-serving"
    assert not tracer().start_span("x").is_recording()


@pytest.mark.db
def test_serve_starts_the_app_with_defaults(cli_table, monkeypatch):
    code, _, _ = run(*fake_args(cli_table), "ingest", str(SAMPLE), "--reset")
    assert code == 0
    started = {}

    def fake_run(app, host, port):
        started.update(app=app, host=host, port=port)

    monkeypatch.setattr("uvicorn.run", fake_run)

    code, _, err = run(*fake_args(cli_table), "serve")

    assert code == 0, err
    assert (started["host"], started["port"]) == ("127.0.0.1", 8000)
    assert started["app"].title == "CourseMate"


@pytest.mark.db
def test_serve_fails_with_the_usual_message_for_a_different_embedding_model(cli_table):
    code, _, _ = run(*fake_args(cli_table), "ingest", str(SAMPLE), "--reset")
    assert code == 0

    code, _, err = run(
        "--provider", "ollama", "--db-url", TEST_DB, "--table", cli_table, "serve", "--llm", "fake"
    )

    assert code == 1
    assert "--reset" in err


def test_eval_retrieval_with_fake_models():
    golden = Path(__file__).parents[1] / "evals" / "retrieval_golden.jsonl"

    code, out, _ = run("--provider", "fake", "eval-retrieval", str(SAMPLE), str(golden))

    assert code == 0
    assert "embedding model: fake" in out
    assert "recall@3" in out
    for mode in ("vector", "keyword", "hybrid"):
        assert any(line.split()[0] == mode for line in out.splitlines())
    assert "questions: 13 keyword, 12 paraphrase" in out


def test_eval_retrieval_release_gate():
    args = ["--provider", "fake", "eval-retrieval", str(SAMPLE), str(GOLDEN), "--min-recall"]

    code, out, _ = run(*args, "0.70")
    assert code == 0
    assert out.splitlines()[-1] == "gate passed: vector recall@3 0.76 >= 0.70"

    code, _, err = run(*args, "0.80")
    assert code == 1
    assert "GATE FAILED: vector recall@3 0.76 < 0.80" in err


def test_eval_retrieval_can_save_the_run(tmp_path):
    golden = Path(__file__).parents[1] / "evals" / "retrieval_golden.jsonl"
    saved = tmp_path / "runs" / "fake.json"

    code, out, _ = run(
        "--provider", "fake", "eval-retrieval", str(SAMPLE), str(golden), "--save", str(saved)
    )

    assert code == 0
    assert "saved run to" in out
    run_data = json.loads(saved.read_text(encoding="utf-8"))
    assert run_data["model"] == "fake"
    assert list(run_data["modes"]) == ["vector", "keyword", "hybrid"]


@pytest.mark.db
def test_agent_shows_the_draft_and_a_no_sends_nothing(cli_table, tmp_path, monkeypatch):
    code, _, _ = run(*fake_args(cli_table), "ingest", str(SAMPLE), "--reset")
    assert code == 0
    scripted = FakeClient(
        [
            [ToolCall("draft_announcement", {"title": "Lab 4", "body": "Lab 4 is due Friday."})],
            [ToolCall("send_announcement", {"draft_id": 1})],
            "I drafted the Lab 4 reminder but it was not sent.",
        ]
    )
    monkeypatch.setattr("coursemate.cli.make_models", lambda args: (FakeEmbedder(), scripted))
    asked = []
    monkeypatch.setattr("builtins.input", lambda prompt="": asked.append(prompt) or "n")

    code, out, err = run(
        *fake_args(cli_table),
        "agent",
        "Write an announcement reminding students when Lab 4 is due, and send it.",
        "--outbox",
        str(tmp_path / "outbox"),
    )

    assert code == 0, err
    assert "The agent wants to SEND this announcement:" in out
    assert "# Lab 4" in out
    assert "Lab 4 is due Friday." in out
    assert "error: not approved" in out
    assert "I drafted the Lab 4 reminder but it was not sent." in out
    assert asked == ["Send it? [y/N] "]
    assert "(stopped: answer, 3 steps, 300 input tokens)" in err
    assert "(outbox: drafts [1], sent [])" in err


def test_approve_asks_and_only_y_approves(tmp_path, monkeypatch):
    outbox = Outbox(tmp_path / "outbox")
    outbox.save_draft("Lab 4", "Lab 4 is due Friday of week 5.")
    answers = iter(["", "y"])
    asked = []
    monkeypatch.setattr("builtins.input", lambda prompt="": asked.append(prompt) or next(answers))

    code, out, _ = run("approve", "1", "--outbox", str(tmp_path / "outbox"))

    assert code == 1
    assert "# Lab 4" in out
    assert outbox.approved_ids() == []

    code, _, _ = run("approve", "1", "--outbox", str(tmp_path / "outbox"))

    assert code == 0
    assert outbox.approved_ids() == [1]
    assert asked == ["Approve draft 1 for sending, exactly as shown? [y/N] "] * 2


def test_approve_an_unknown_draft_says_so(tmp_path, monkeypatch):
    def no_input(prompt=""):
        raise AssertionError("there is nothing to approve, so nothing should be asked")

    monkeypatch.setattr("builtins.input", no_input)

    code, _, err = run("approve", "7", "--outbox", str(tmp_path / "outbox"))

    assert code == 1
    assert "no draft 7; drafts: none" in err
