import dataclasses
from pathlib import Path

import pytest

pytest.importorskip("claude_agent_sdk")  # an optional extra: CI does not install it

from claude_agent_sdk import (  # noqa: E402
    AssistantMessage,
    ClaudeSDKError,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultError,
    ResultMessage,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from coursemate.agent import run_agent  # noqa: E402
from coursemate.agent_tools import CourseTools, Outbox  # noqa: E402
from coursemate.embeddings import FakeEmbedder  # noqa: E402
from coursemate.llm import FakeClient, LLMError, ToolCall  # noqa: E402
from coursemate.retrieval_eval import build_index  # noqa: E402
from coursemate.sdk_agent import (  # noqa: E402
    build_server,
    make_options,
    make_permission_check,
    run_sdk,
    wrap,
)

SAMPLE = Path(__file__).parents[1] / "notes" / "sample"


@pytest.fixture(scope="module")
def index():
    embedder = FakeEmbedder()
    return embedder, build_index(SAMPLE, embedder)


@pytest.fixture
def course(index, tmp_path):
    embedder, store = index
    return CourseTools(embedder, store, FakeClient([]), Outbox(tmp_path / "outbox"), min_score=0.1)


def fake_ask(answer):
    """An `ask` that gives a fixed answer and remembers the prompts it was shown."""
    prompts = []

    def ask(prompt):
        prompts.append(prompt)
        return answer

    return ask, prompts


@pytest.mark.anyio
async def test_wrap_returns_the_result_as_json_text(course):
    result = await wrap(course.search_notes)({"query": "Lab 4 due date"})

    assert "is_error" not in result
    assert result["content"][0]["type"] == "text"
    assert "Friday of week 5" in result["content"][0]["text"]


@pytest.mark.anyio
async def test_wrap_turns_an_exception_into_an_error_result(course):
    result = await wrap(course.send_announcement)({"draft_id": 9})

    assert result["is_error"] is True
    assert result["content"][0]["text"] == "error: LookupError: no draft 9; drafts: none"


def test_build_server_is_an_sdk_server_named_coursemate(course):
    server = build_server(course)

    assert server["type"] == "sdk"
    assert server["name"] == "coursemate"


@pytest.mark.anyio
async def test_a_no_denies_the_send_and_says_nothing_was_sent(course):
    course.draft_announcement("Lab 4", "Lab 4 is due Friday.")
    ask, prompts = fake_ask("n")
    can_use = make_permission_check(course.outbox, ask)

    decision = await can_use("mcp__coursemate__send_announcement", {"draft_id": 1}, None)

    assert isinstance(decision, PermissionResultDeny)
    assert "nothing was sent" in decision.message
    assert prompts == ["Send it? [y/N] "]


@pytest.mark.anyio
async def test_a_yes_allows_the_send(course):
    course.draft_announcement("Lab 4", "Lab 4 is due Friday.")
    ask, _ = fake_ask("y")
    can_use = make_permission_check(course.outbox, ask)

    decision = await can_use("mcp__coursemate__send_announcement", {"draft_id": 1}, None)

    assert isinstance(decision, PermissionResultAllow)


@pytest.mark.anyio
async def test_any_other_tool_is_denied_without_asking(course):
    ask, prompts = fake_ask("y")
    can_use = make_permission_check(course.outbox, ask)

    decision = await can_use("Bash", {"command": "echo hi"}, None)

    assert isinstance(decision, PermissionResultDeny)
    assert prompts == []


def test_the_options_are_locked_down_and_allow_only_the_read_tools(course):
    options = make_options(course, "haiku", 8)

    assert options.tools == []
    assert options.setting_sources == []
    assert sorted(options.allowed_tools) == [
        "mcp__coursemate__draft_announcement",
        "mcp__coursemate__make_quiz",
        "mcp__coursemate__search_notes",
    ]


# run_sdk, with a fake query(): these tests never start Claude Code.


@pytest.fixture
def sdk(monkeypatch):
    """Replace query() with a script: messages to yield, errors to raise, coroutines to run."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    def install(*script):
        seen = {"calls": 0, "closed": False}

        async def fake_query(*, prompt, options):
            seen["calls"] += 1
            seen["options"] = options
            seen["prompt"] = [item async for item in prompt]
            try:
                for item in script:
                    if isinstance(item, Exception):
                        raise item
                    if callable(item):
                        await item(options)
                    else:
                        yield item
            finally:
                seen["closed"] = True

        monkeypatch.setattr("coursemate.sdk_agent.query", fake_query)
        return seen

    return install


def result_message(**changes):
    fields = {
        "subtype": "success",
        "duration_ms": 10,
        "duration_api_ms": 5,
        "is_error": False,
        "num_turns": 2,
        "session_id": "s",
        "result": "Friday of week 5.",
    }
    return ResultMessage(**{**fields, **changes})


def says(*blocks, message_id=None):
    return AssistantMessage(content=list(blocks), model="haiku", message_id=message_id)


def test_run_sdk_returns_the_answer_in_our_shape(course, sdk):
    usage = {
        "input_tokens": 10,
        "cache_creation_input_tokens": 200,
        "cache_read_input_tokens": 3000,
        "output_tokens": 50,
    }
    search = ToolUseBlock("a", "mcp__coursemate__search_notes", {"query": "Lab 4"})
    bash = ToolUseBlock("b", "Bash", {"command": "echo hi"})
    found = [{"type": "text", "text": "Lab 4 is due Friday."}]
    seen = sdk(
        says(search, message_id="m1"),
        says(bash, message_id="m1"),
        UserMessage(content=[ToolResultBlock("a", found)]),
        says(TextBlock("Friday of week 5."), message_id="m2"),
        result_message(usage=usage),
    )

    result = run_sdk(None, "When is Lab 4 due?", course.registry())

    assert result.answer == "Friday of week 5."
    assert result.stopped == "answer"
    assert result.steps == 2
    assert result.input_tokens == 3210
    assert result.tool_calls == ["search_notes", "Bash"]
    assert [m["role"] for m in result.messages] == [
        "system",
        "user",
        "assistant",
        "tool",
        "assistant",
    ]
    assert [c["function"]["name"] for c in result.messages[2]["tool_calls"]] == [
        "search_notes",
        "Bash",
    ]
    assert result.messages[3] == {
        "role": "tool",
        "tool_name": "search_notes",
        "content": "Lab 4 is due Friday.",
    }
    assert seen["prompt"][0]["message"]["content"] == "When is Lab 4 due?"
    assert seen["closed"] is True


@pytest.mark.parametrize("usage", [None, {"input_tokens": 7, "cache_read_input_tokens": None}])
def test_run_sdk_counts_missing_usage_as_zero(course, sdk, usage):
    sdk(result_message(usage=usage))

    result = run_sdk(None, "task", course.registry())

    assert result.input_tokens == (7 if usage else 0)


@pytest.mark.parametrize(
    ("said", "allowed"), [(True, True), (False, False), (None, False), ("n", False)]
)
def test_run_sdk_sends_only_on_a_real_yes(course, sdk, said, allowed):
    asked = []
    decisions = []

    def approve(call):
        asked.append(call)
        return said

    async def try_tools(options):
        for name in ("mcp__coursemate__send_announcement", "Bash", "mcp__other__send_announcement"):
            decisions.append(await options.can_use_tool(name, {"draft_id": 1}, None))

    sdk(try_tools, result_message())

    run_sdk(None, "Send it.", course.registry(), approve=approve)

    assert asked == [ToolCall("send_announcement", {"draft_id": 1})]
    assert isinstance(decisions[0], PermissionResultAllow if allowed else PermissionResultDeny)
    if not allowed:
        assert "nothing was sent" in decisions[0].message
    assert all(isinstance(d, PermissionResultDeny) for d in decisions[1:])


def test_run_sdk_denies_the_send_when_nobody_is_wired_up(course, sdk):
    decisions = []

    async def try_send(options):
        name = "mcp__coursemate__send_announcement"
        decisions.append(await options.can_use_tool(name, {"draft_id": 1}, None))

    sdk(try_send, result_message())

    run_sdk(None, "Send it.", course.registry())

    assert isinstance(decisions[0], PermissionResultDeny)


def test_run_sdk_stops_at_the_step_limit_and_reads_no_further(course, sdk):
    call = ToolCall("search_notes", {"query": "Lab 4"})
    ours = run_agent(FakeClient([[call]]), "task", course.registry(), max_steps=1)
    seen = sdk(
        result_message(subtype="error_max_turns", is_error=True, result=None, num_turns=2),
        ResultError("Claude Code returned an error result: error_max_turns"),
    )

    result = run_sdk(None, "task", course.registry(), max_steps=1)

    assert (result.stopped, result.steps, result.answer) == ("max_steps", 1, ours.answer)
    assert seen["closed"] is True


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        (
            {"subtype": "error_during_execution", "is_error": True, "errors": ["it broke"]},
            "it broke",
        ),
        ({"is_error": True, "result": "API Error: 529 overloaded"}, "529 overloaded"),
    ],
)
def test_run_sdk_raises_llm_error_for_an_error_result(course, sdk, changes, expected):
    sdk(result_message(**changes))

    with pytest.raises(LLMError, match=expected):
        run_sdk(None, "task", course.registry())


def test_run_sdk_reports_a_blank_reply_like_run_agent(course, sdk):
    ours = run_agent(FakeClient([""]), "task", course.registry())
    sdk(result_message(result="  \n"))

    result = run_sdk(None, "task", course.registry())

    assert (result.stopped, result.answer) == ("empty", ours.answer)


@pytest.mark.parametrize(
    ("script", "expected"),
    [([], "without a result"), ([ClaudeSDKError("no CLI")], "no CLI")],
)
def test_run_sdk_raises_llm_error_when_there_is_no_result(course, sdk, script, expected):
    sdk(*script)

    with pytest.raises(LLMError, match=expected):
        run_sdk(None, "task", course.registry())


def test_run_sdk_refuses_to_start_with_an_api_key(course, sdk, monkeypatch):
    seen = sdk(result_message())
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")

    with pytest.raises(LLMError, match="ANTHROPIC_API_KEY is set"):
        run_sdk(None, "task", course.registry())

    assert seen["calls"] == 0


def test_run_sdk_is_as_locked_down_as_make_options(course, sdk):
    seen = sdk(result_message())

    run_sdk(None, "task", course.registry(), max_steps=3)

    used, expected = seen["options"], make_options(course, "haiku", 3)
    assert used.tools == []
    assert used.setting_sources == []
    assert "mcp__coursemate__send_announcement" not in used.allowed_tools
    assert list(used.mcp_servers) == list(expected.mcp_servers)
    # Every other field is identical; these two hold objects that are built fresh each time.
    for field in dataclasses.fields(used):
        if field.name not in ("mcp_servers", "can_use_tool"):
            assert getattr(used, field.name) == getattr(expected, field.name), field.name
