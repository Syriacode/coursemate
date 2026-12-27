"""The CourseMate agent as a LangGraph graph: the same loop as agent.py, with saved state.

    START -> model -> tools -> model -> ... -> END
                +-> human -> tools          (when a call needs a yes)

A checkpointer saves the state after every node, so a run can stop and continue later.
The human node pauses the run until someone answers.

Needs the optional extra: pip install -e ".[graph]"
"""

import json
import operator
from collections.abc import Callable, Sequence
from typing import Annotated, Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, RetryPolicy, StateSnapshot, interrupt  # noqa: F401

from coursemate.agent import (
    AGENT_SYSTEM,
    AgentResult,
    Approver,
    deny_all,
    run_tool,
    show_message,
)
from coursemate.agent_tools import NEEDS_APPROVAL, TOOL_SCHEMAS
from coursemate.llm import (
    LLMClient,
    LLMError,
    LLMResponse,
    Message,
    ToolCall,
    assistant_message,
)


class State(TypedDict):
    """Everything one run knows. Only plain values, because it gets saved.

    The second part of Annotated is the reducer: how LangGraph merges what a node returns.
    """

    messages: Annotated[list[Message], operator.add]  # added to
    steps: Annotated[int, operator.add]
    input_tokens: Annotated[int, operator.add]
    tool_calls: Annotated[list[str], operator.add]
    approved: list[int]  # no reducer: replaced


def wanted_calls(state: State) -> list[ToolCall]:
    """The tool calls the last message asks for, or an empty list."""
    return [
        ToolCall(call["function"]["name"], call["function"]["arguments"])
        for call in state["messages"][-1].get("tool_calls", [])
    ]


def human(state: State) -> dict[str, Any]:
    """Pause once per call that needs a yes; remember which positions were approved."""
    approved = []
    for position, call in enumerate(wanted_calls(state)):
        if call.name in NEEDS_APPROVAL:
            # first run: stops here. After Command(resume=...): the node restarts from the top,
            # and this line returns the answer instead of stopping.
            answer = interrupt({"name": call.name, "arguments": call.arguments})
            if answer is True:  # anything else is a no
                approved.append(position)
    return {"approved": approved}


def fixed_answer(answer: bool) -> Approver:
    """An approver for a question that was already answered."""
    return lambda call: answer


def build_graph(
    client: LLMClient,
    tools: dict[str, Callable[..., Any]],
    checkpointer: BaseCheckpointSaver,
    *,
    max_steps: int = 6,
    retry_wait: float = 0.5,
) -> CompiledStateGraph:
    """Wire the nodes and edges. A node returns only what changed."""

    def model(state: State) -> dict[str, Any]:
        response = client.chat(state["messages"], tools=TOOL_SCHEMAS)
        return {
            "messages": [assistant_message(response)],
            "steps": 1,
            "input_tokens": response.input_tokens,
        }

    def run_tools(state: State) -> dict[str, Any]:
        messages: list[Message] = []
        names = []
        for position, call in enumerate(wanted_calls(state)):
            names.append(call.name)
            # run_tool still decides. A yes counts only for the position it was given to.
            content = run_tool(call, tools, fixed_answer(position in state["approved"]))
            messages.append({"role": "tool", "tool_name": call.name, "content": content})
        return {"messages": messages, "tool_calls": names, "approved": []}

    def after_model(state: State) -> str:
        calls = wanted_calls(state)
        if not calls:
            return END
        return "human" if any(call.name in NEEDS_APPROVAL for call in calls) else "tools"

    def after_tools(state: State) -> str:
        # The step limit: this edge does the job of agent.py's `for` loop.
        return END if state["steps"] >= max_steps else "model"

    graph = StateGraph(State)
    graph.add_node(
        "model",
        model,
        # Asking the model again changes nothing, so this node may be retried.
        retry_policy=RetryPolicy(
            max_attempts=3,
            initial_interval=retry_wait,
            retry_on=LLMError,
            # Jitter adds up to 1 s of random wait, even when initial_interval is 0.
            jitter=retry_wait > 0,
        ),
    )
    # No retry policy: a tool may already have done its work before it failed.
    graph.add_node("tools", run_tools)
    graph.add_node("human", human)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", after_model, ["human", "tools", END])
    graph.add_edge("human", "tools")
    graph.add_conditional_edges("tools", after_tools, ["model", END])
    return graph.compile(checkpointer=checkpointer)


def start_state(task: str) -> State:
    return {
        "messages": [
            {"role": "system", "content": AGENT_SYSTEM},
            {"role": "user", "content": task},
        ],
        "steps": 0,
        "input_tokens": 0,
        "tool_calls": [],
        "approved": [],
    }


def thread(thread_id: str, max_steps: int) -> dict[str, Any]:
    """The config that names a run. recursion_limit is LangGraph's own cap on node runs."""
    return {"configurable": {"thread_id": thread_id}, "recursion_limit": 3 * max_steps + 2}


def advance(
    graph: CompiledStateGraph,
    given: Any,
    config: dict[str, Any],
    *,
    verbose: bool = False,
) -> StateSnapshot:
    """Run until the graph ends or pauses. given=None continues from the last checkpoint."""
    for chunk in graph.stream(given, config, stream_mode="updates"):
        if not verbose:
            continue
        for node, update in chunk.items():
            if node == "__interrupt__":  # the pause itself, not a node
                continue
            print(f"node {node}")
            if isinstance(update, dict):
                for message in update.get("messages", []):
                    show_message(message)
    return graph.get_state(config)


def to_result(state: State) -> AgentResult:
    """The final state as the same AgentResult that run_agent returns."""
    last = state["messages"][-1]
    if last["role"] == "tool":
        # The run ended right after the tools: the step limit.
        answer = f"I hit the step limit ({state['steps']}) before finishing."
        stopped = "max_steps"
    elif not last["content"].strip():
        answer, stopped = "The model returned an empty reply.", "empty"
    else:
        answer, stopped = last["content"], "answer"
    return AgentResult(
        answer,
        stopped,
        state["steps"],
        state["input_tokens"],
        state["tool_calls"],
        state["messages"],
    )


def run_graph(
    client: LLMClient,
    task: str,
    tools: dict[str, Callable[..., Any]],
    *,
    approve: Approver = deny_all,
    max_steps: int = 6,
    retry_wait: float = 0.5,
) -> AgentResult:
    """A drop-in for run_agent: each time the graph pauses, ask `approve` and continue."""
    graph = build_graph(client, tools, InMemorySaver(), max_steps=max_steps, retry_wait=retry_wait)
    config = thread("run", max_steps)
    snapshot = advance(graph, start_state(task), config)
    while snapshot.interrupts:
        answer = approve(ToolCall(**snapshot.interrupts[0].value))
        snapshot = advance(graph, Command(resume=answer), config)
    return to_result(snapshot.values)


def _field(content: str, key: str) -> Any:
    """One value from a tool result, or None if the result is an error text."""
    try:
        return json.loads(content).get(key)
    except json.JSONDecodeError:
        return None


class DemoClient:
    """A scripted model for --provider fake: search, draft, send, answer.

    It remembers nothing. It picks its step by counting the assistant messages it is given,
    so a new program that resumes a saved run continues at the right step.
    """

    model = "demo"

    def chat(
        self,
        messages: Sequence[Message],
        *,
        schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        tools: Sequence[dict[str, Any]] | None = None,
    ) -> LLMResponse:
        turn = sum(message["role"] == "assistant" for message in messages)
        last = messages[-1]["content"]
        text = ""
        calls: list[ToolCall] = []
        if turn == 0:
            calls = [ToolCall("search_notes", {"query": "Lab 4 due date"})]
        elif turn == 1:
            draft = {"title": "Lab 4", "body": "Lab 4 is due Friday of week 5."}
            calls = [ToolCall("draft_announcement", draft)]
        elif turn == 2:
            draft_id = _field(last, "draft_id")
            if draft_id is None:
                text = "I could not draft the reminder, so nothing was sent."
            else:
                calls = [ToolCall("send_announcement", {"draft_id": draft_id})]
        elif _field(last, "status") == "sent":
            text = "The Lab 4 reminder was sent."
        else:
            text = "The Lab 4 reminder was not sent."
        return LLMResponse(text, self.model, 0, 0, 0.0, calls)
