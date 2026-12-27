"""The graph must behave exactly like the hand-written loop in agent.py."""

import pytest

pytest.importorskip("langgraph")  # an optional extra: CI does not install it yet

from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402

from coursemate.agent import run_agent  # noqa: E402
from coursemate.agent_tools import CourseTools, Outbox  # noqa: E402
from coursemate.embeddings import FakeEmbedder  # noqa: E402
from coursemate.graph_agent import (  # noqa: E402
    advance,
    build_graph,
    run_graph,
    start_state,
    thread,
    to_result,
)
from coursemate.llm import FakeClient, LLMError  # noqa: E402
from coursemate.retrieval_eval import build_index  # noqa: E402
from tests.test_agent import DRAFT, FINAL, SAMPLE, SEARCH, SEND, TASK, paper_trace  # noqa: E402


@pytest.fixture(scope="module")
def index():
    embedder = FakeEmbedder()
    return embedder, build_index(SAMPLE, embedder)


@pytest.fixture
def new_course(index, tmp_path):
    """Make CourseTools with its own outbox, so both engines start from draft 1."""
    embedder, store = index

    def make(name):
        return CourseTools(embedder, store, FakeClient([]), Outbox(tmp_path / name), min_score=0.1)

    return make


def test_paper_trace_is_equal_to_the_loop(new_course):
    loop_course, graph_course = new_course("loop"), new_course("graph")
    loop_fake, graph_fake = paper_trace(), paper_trace()

    expected = run_agent(loop_fake, TASK, loop_course.registry())
    result = run_graph(graph_fake, TASK, graph_course.registry())

    assert result == expected
    assert len(result.messages) == 9
    assert graph_fake.calls == loop_fake.calls  # the model saw the same input every time
    assert graph_fake.tools_seen == loop_fake.tools_seen
    assert graph_course.outbox.draft_ids() == [1]
    assert graph_course.outbox.sent_ids() == []


def test_an_empty_reply_is_equal_to_the_loop(new_course):
    expected = run_agent(FakeClient(["   "]), TASK, new_course("loop").registry())
    result = run_graph(FakeClient(["   "]), TASK, new_course("graph").registry())

    assert result == expected
    assert result.stopped == "empty"


@pytest.mark.parametrize(
    ("max_steps", "stopped"), [(2, "max_steps"), (3, "max_steps"), (4, "answer")]
)
def test_the_step_limit_is_equal_to_the_loop(new_course, max_steps, stopped):
    expected = run_agent(paper_trace(), TASK, new_course("loop").registry(), max_steps=max_steps)
    result = run_graph(paper_trace(), TASK, new_course("graph").registry(), max_steps=max_steps)

    assert result == expected
    assert result.stopped == stopped


def test_one_llm_error_is_retried_and_is_not_a_step(new_course):
    fake = FakeClient([LLMError("busy"), [SEARCH], [DRAFT], [SEND], FINAL])

    expected = run_agent(paper_trace(), TASK, new_course("loop").registry())
    result = run_graph(fake, TASK, new_course("graph").registry(), retry_wait=0)

    assert result == expected
    assert result.steps == 4
    assert len(fake.calls) == 5  # four steps and one retry


def test_after_three_errors_a_new_graph_continues_where_it_stopped(new_course):
    course = new_course("graph")
    searches = []

    def search_notes(query):
        searches.append(query)
        return course.search_notes(query)

    tools = {**course.registry(), "search_notes": search_notes}
    checkpointer = InMemorySaver()
    config = thread("t1", 6)
    broken = FakeClient([[SEARCH], LLMError("down"), LLMError("down"), LLMError("down")])
    graph = build_graph(broken, tools, checkpointer, retry_wait=0)

    with pytest.raises(LLMError):
        advance(graph, start_state(TASK), config)
    assert len(broken.calls) == 4  # the search step, then three attempts

    working = FakeClient([[DRAFT], [SEND], FINAL])
    graph = build_graph(working, tools, checkpointer, retry_wait=0)
    result = to_result(advance(graph, None, config).values)

    assert len(working.calls[0]) == 4  # system, user, "wants search", search result
    assert len(searches) == 1
    assert result == run_agent(paper_trace(), TASK, new_course("loop").registry())
