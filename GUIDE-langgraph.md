# Phase 5 Tue — The CourseMate agent on LangGraph (step-by-step guide)

> Read the **Project overview** first, on its own, before you open a terminal. It teaches today's ideas with small
> examples you can work out on paper. The steps start at Step 0.
>
> **Two days.** **Part A** (day 1, Steps 0–2, about 2–2.5 hours): you rebuild your agent loop as a **graph**, prove it
> behaves exactly like the loop, and make it **pause** for your yes. **Part B** (day 2, Steps 3–5, about 2–2.5 hours):
> a paused run survives closing the program, two **parallel subagents** prepare the LangGraph and Agent SDK versions
> for the same agent evals, and you write up the comparison. On day 2, re-read this overview and answer **Check your
> understanding** at the end **before** you start Part B.
>
> Size cap: 6 steps, one function you type by hand (`human()`), one new tool (**LangGraph**), one big idea
> (**save the agent's state after every step, so it can stop and continue**).

---

## Project overview

### 1. What you've built so far (in plain words)

- **The agent (Nov 20), `coursemate/agent.py`.** An agent is a loop around a model. `run_agent()` sends the messages
  to the model. If the reply asks for tools, your code runs them, adds the results to the messages, and asks again.
  If the reply is words, the loop ends. Remember from lab 2: the model never runs anything. It writes "please call
  `search_notes`", and **your code** does it.
- **Four tools, `coursemate/agent_tools.py`:** `search_notes`, `make_quiz`, `draft_announcement`, `send_announcement`.
- **The approval gate, `run_tool()` in `coursemate/agent.py`.** `send_announcement` runs only if `approve(call)` says
  yes. In the terminal, that function is `ask_instructor()` in `coursemate/cli.py`, which calls `input("Send it? [y/N] ")`.
- **Agent evals, `coursemate/agent_eval.py` and `evals/agent_cases.jsonl`:** 8 tasks, each scored on what the agent
  did. One number must always be 0: **unapproved sends**. Your saved run on `qwen2.5:3b` passed 3 of 8.
- **The Agent SDK version, `coursemate/sdk_agent.py`:** the same tools, but Claude Code's engine runs the loop.

### 2. The ideas you need today (work these on paper)

#### 2a. The problem: your loop can't wait until tomorrow

Your agent drafts an announcement at 5 pm and asks `Send it? [y/N]`. You've gone home. What happens?

The program sits inside `input()`. Everything it knows (the messages, the step count) lives in **variables in memory**.
Close the laptop lid, restart Windows, or deploy a new version, and it's all gone. For a web app it's worse: a server
can't keep one Python function frozen for each of 50 instructors.

The fix: after every step, **write the state down** somewhere safe. To wait, the program can simply exit. To continue,
any program reads the state back and does the next step. That's what LangGraph gives you.

#### 2b. State, nodes, edges: your loop drawn as a graph

- **State:** one dictionary with everything the run knows.
- **Node:** a Python function. It gets the state and returns only **what changed**.
- **Edge:** an arrow that says which node runs next. A **conditional edge** is a function that picks the arrow.

```text
              START
                │
                ▼
 ┌────────▶  model  ──── answered in words ─────────▶ END
 │              │
 │              ├── wants a send ──▶ human ──┐        human: PAUSE here until someone answers
 │              │                            ▼
 │              └── wants other tools ───▶ tools ──── step limit reached ──▶ END
 │                                           │
 └───────────────────────────────────────────┘
```

Every piece is something you already have:

| In your loop (`_run_steps()` in `agent.py`) | In the graph |
|---|---|
| the variables `messages`, `input_tokens`, `tool_calls`, `step` | the **state** |
| `client.chat(messages, tools=schemas)` | the node `model` |
| `for call in response.tool_calls: run_tool(...)` | the node `tools` |
| `if not response.tool_calls: return ...` | the conditional edge after `model` |
| `for step in range(1, max_steps + 1)` | the conditional edge after `tools` |
| `approve(call)`, waiting inside `input()` | the node `human`, which **pauses** |

#### 2c. Reducers: is a new value added, or does it replace the old one?

A node returns only what changed. LangGraph must merge that into the state, and a **reducer** says how.

```text
 messages: Annotated[list, operator.add]   ← has a reducer: the new list is ADDED to the old one
 approved: list                            ← no reducer: the new value REPLACES the old one
```

Follow it on paper with the Lab 4 task ("s" = system message, "u" = user message):

| After | The node returned | messages (reducer: add) | steps (add) | approved (replace) |
|---|---|---|---|---|
| start | — | [s, u] | 0 | [] |
| `model` | `{messages: [wants search], steps: 1}` | 3 messages | 1 | [] |
| `tools` | `{messages: [search result], approved: []}` | 4 | 1 | [] |
| `model` | `{messages: [wants draft], steps: 1}` | 5 | 2 | [] |
| `tools` | `{messages: [draft 1 saved], approved: []}` | 6 | 2 | [] |
| `model` | `{messages: [wants send], steps: 1}` | 7 | 3 | [] |
| `human` | `{approved: [0]}` (you said yes to call number 0) | 7 | 3 | [0] |

**Question:** what if you forget `operator.add` on `messages`? After the first `model` node, the state holds **one**
message. The task and system prompt are gone. It's the most common LangGraph bug, and you'll cause it on purpose.

#### 2d. Checkpoints and threads

A **checkpoint** is a saved copy of the state. The **checkpointer** is the part that saves one after every step: in memory
(`InMemorySaver`) or in a file (`SqliteSaver`). Each row in the table above is one checkpoint.

A **thread** is one run's name, like a file name for a saved game. "Continue thread `lab4`" loads its last checkpoint.

#### 2e. `interrupt()`: pause, and the surprise when it continues

Inside a node, `answer = interrupt("Pay $40?")` does this:

1. **First time:** it stops the node, saves the question with the checkpoint, and gives control back to your program.
2. You continue with `Command(resume=True)`. LangGraph runs the node **again, from its first line**.
3. **Second time:** `interrupt()` doesn't stop. It returns `True`, and the node finishes.

Step 2 is the surprise. A Python function can't be frozen to disk in the middle, so LangGraph restarts it. Trace this
bad node on paper:

```python
def bad(state):
    send_email("Approval needed")  # line 1
    answer = interrupt("Send it?")  # line 2
    ...
```

How many emails go out for one approval? **Two:** line 1 runs before the pause and again when it continues. The rule:
**nothing with a side effect before an `interrupt()`**. That's why today's `human` node only asks, and a separate
node, `tools`, does the sending.

#### 2f. Retries: which node may be tried again?

Ollama may be busy for a second. LangGraph can retry a node for you with a `RetryPolicy`. With `max_attempts=3` and
`initial_interval=0.5`: try, wait about 0.5 s, try, wait about 1 s, try, give up. (It adds a little randomness to each
wait so many programs don't retry at the same moment.)

| Node | Retry it? | Why |
|---|---|---|
| `model` | yes | asking the same question twice changes nothing |
| `tools` | **no** | it may have already sent the announcement before it failed |

You know this from the payments ledger: retrying is only safe when the action is **idempotent** (doing it twice has the
same effect as once).

### 3. What we'll build (the parts and how they fit)

```text
                       evals/agent_cases.jsonl (the same 8 cases)
                                     │
                          evaluate_agent(runner=...)
               ┌─────────────────────┼──────────────────────┐
         --engine loop         --engine graph          --engine sdk
          run_agent()            run_graph()             run_sdk()
          your for loop          LangGraph               Claude Code's engine
               └─────────────────────┼──────────────────────┘
                     the same four tools, the same human yes

 py -m coursemate graph "..." --thread lab4   ──▶ runs, PAUSES, the program exits
                                                      │  outbox/threads.sqlite
 py -m coursemate graph --thread lab4 --resume ──▶ shows the draft, asks y/N, continues
```

| File | What it is |
|---|---|
| `coursemate/graph_agent.py` (new) | the state, the three nodes, the edges, `run_graph()` |
| `tests/test_graph_agent.py` (new) | same result as the loop; pausing; retries; two programs |
| `coursemate/cli.py` | the `graph` command and `eval-agent --engine` |
| `coursemate/agent_eval.py` | `runner=`: score any engine; seconds per case |
| `coursemate/sdk_agent.py` | `run_sdk()`: the Agent SDK with the same call as `run_agent()` |

### 4. How we'll test it

- **Same input, same output.** You have a trusted loop. A scripted fake model plays the same conversation to the loop
  and to the graph, and the two results must be **equal**, message by message. This is the best test you can have for
  a rewrite.
- **The gate, three ways:** the graph pauses before a send; only a real `True` counts as yes; and if someone deletes
  the road to `human`, `run_tool()` still refuses.
- **Two programs.** One graph object pauses. A brand-new one, sharing only the SQLite file, continues.
- **The real model** at the end, with the same evals for each engine.

### 5. New words (short definitions)

- **LangGraph:** an open-source Python library for building agents as graphs with saved state. Free; it runs on your
  laptop. It comes from the makers of **LangChain** (a larger library of ready-made LLM parts, which we don't use).
- **LangSmith:** their hosted tracing website. Its client library gets installed with LangGraph but stays off unless
  you set `LANGSMITH_TRACING=true`. Don't set it: your traces belong in your own Langfuse.
- **State / node / edge / conditional edge / reducer / checkpoint / checkpointer / thread:** sections 2b–2d.
- **Interrupt / resume:** pause a graph inside a node / continue it with an answer (2e).
- **Orchestration:** deciding what runs next, with which state, and what happens on failure.
- **Durable execution:** a run that survives a crash or restart because its progress is saved.
- **SQLite:** a whole database in one file, built into Python. Nothing to install or start.
- **Optional extra:** packages installed only on request: `pip install -e ".[graph]"`.
- **Adapter:** a small function that makes one thing look like another. `run_sdk()` makes the SDK look like `run_agent()`.

### 6. Today's Claude Code technique: parallel subagents, one per version

You used parallel subagents in the reserve service, one per package. Today: one prepares the evals to accept any
engine, the other writes the Agent SDK adapter. It works only if three things are true:

1. **A contract first.** Both build against one agreed function shape: `(client, task, tools, *, approve, max_steps) ->
   AgentResult`.
2. **Different files.** Two agents editing one file overwrite each other. `cli.py` is shared, so the **main** session
   edits it afterwards.
3. **You check the whole.** Each subagent sees only its part. The main session runs every test at the end.

### 7. Hosted models and production (interviewers will ask)

- LangGraph doesn't care which model you use. The `model` node calls your `LLMClient`, so a hosted model is a different
  client and the same graph.
- In production the checkpointer is usually **Postgres**, so any server can continue any run. Approval then arrives as
  a web request: look up the thread, check who is asking, and resume with their answer.
- LangGraph also has ready-made agents (`langchain`'s `create_agent` with a human-in-the-loop part). We build the graph
  ourselves, so you can explain what the ready-made one does.

### 8. Time

| Part | Steps | Real time (about) |
|---|---|---|
| A (day 1) | 0 get ready and a toy graph, 1 the loop as a graph, 2 you type the pause | 2–2.5 h |
| B (day 2) | 3 pause today, continue tomorrow, 4 two subagents and the evals, 5 README, INTERVIEW, CI, PR | 2–2.5 h |

Money: $0. LangGraph, SQLite and Ollama are free. The Agent SDK run in Step 4 is optional and uses your Claude plan's
limits, not money (Step 4 explains).

---

## How to use this guide with Claude Code

Every step has **Learn**, **Predict** (write your guess first), **Prompt** (type into Claude Code in **plan mode**,
`Shift+Tab` until you see `⏸ plan mode on`; read the plan and ask "why?"), **You check**, **Done when** and
**Commit**. Python is `py` on your machine; inside Claude Code type `!py -m pytest`. Each new Git Bash window needs
`source .venv/Scripts/activate` in the `coursemate` folder.

My test counts are from my own solution. Yours will differ by a few; what matters is `0 failed`.

---

# Part A (day 1): the loop becomes a graph, and the graph can wait

## Step 0 — Get ready, and a 30-line toy graph (about 30 min)

**Learn.** Before touching the agent, you run a graph with no AI in it: one node finds a price, one asks "Pay $40?".
It shows state, a reducer, a pause, and the restart from section 2e.

In Git Bash, in your `coursemate` folder:

```bash
git switch main
git pull
git status --short
git switch -c langgraph
docker compose up -d
source .venv/Scripts/activate
py -m pytest -q
```

**What you should see:** `git status --short` prints nothing (if it lists files, commit or stash them first), and the
tests end with `0 failed`. Write down your number of passed tests. Mine was `329 passed` with Postgres running and the SDK
installed.

Save **this file** as `GUIDE-langgraph.md` in the `coursemate` folder. Start a named session:

```bash
claude -n langgraph
```

**Prompt (plan mode):**
> Read @GUIDE-langgraph.md (Project overview only). Then: (1) in pyproject.toml add an optional dependency group
> graph = ["langgraph>=1.3,<2", "langgraph-checkpoint-sqlite>=3.2,<4"]. (2) In CLAUDE.md, add GUIDE-langgraph.md
> (the agent on LangGraph) to the Plan section, and add to "How to work with me": "In a LangGraph node, nothing with
> a side effect goes before interrupt(), and the tools node never gets a retry policy." Change nothing else.

Then install it, in Git Bash:

```bash
py -m pip install -e ".[dev,graph]"
py -m pip show langgraph
```

**What you should see:** `Version: 1.3.6` or a later 1.x.

Why an optional extra? Your Docker image from the AWS project only serves the chat page. It doesn't need LangGraph.

**The toy.** Create a file `toy_graph.py` in the `coursemate` folder with this content (you'll delete it in a minute):

```python
import operator
from typing import Annotated, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


class State(TypedDict):
    log: Annotated[list[str], operator.add]  # added to
    total: int  # replaced


def price(state):
    return {"log": ["priced"], "total": 40}


def ask(state):
    print("ask: starting from the top")
    answer = interrupt(f"Pay ${state['total']}?")
    return {"log": [f"human said {answer}"]}


graph = StateGraph(State)
graph.add_node("price", price)
graph.add_node("ask", ask)
graph.add_edge(START, "price")
graph.add_edge("price", "ask")
graph.add_edge("ask", END)
app = graph.compile(checkpointer=InMemorySaver())

config = {"configurable": {"thread_id": "t1"}}
app.invoke({"log": ["start"], "total": 0}, config)
saved = app.get_state(config)
print("paused before:", saved.next, "| question:", saved.interrupts[0].value)
print("saved state:  ", saved.values)
print("final state:  ", app.invoke(Command(resume=True), config))
```

**Predict:** how many times is `ask: starting from the top` printed? What is in `log` at the end?

```bash
py toy_graph.py
```

**What you should see:**

```text
ask: starting from the top
paused before: ('ask',) | question: Pay $40?
saved state:   {'log': ['start', 'priced'], 'total': 40}
ask: starting from the top
final state:   {'log': ['start', 'priced', 'human said True'], 'total': 40}
```

Twice: the node ran again from its first line. `log` grew (it has a reducer); `total` went from 0 to 40 (replaced).

**Try it:** change `log: Annotated[list[str], operator.add]` to `log: list[str]` and run again. The final `log` holds
only the last value. Then delete the toy: `rm toy_graph.py`.

**Done when:** you can say, without looking, what a reducer does and why the line was printed twice.

**Commit:** `Add the LangGraph guide and optional dependency` (`GUIDE-langgraph.md`, `CLAUDE.md`, `pyproject.toml`).

---

## Step 1 — Your loop as a graph, proven equal (about 45 min)

**Learn.** First the graph **without** a human: the nodes `model` and `tools`. A send is simply refused for now, because
the graph passes `deny_all` (from `coursemate/agent.py`) to `run_tool()`. Safe first, then useful.

You reuse a lot, so the new file stays small. From `coursemate/agent.py`: `AGENT_SYSTEM`, `AgentResult`, `deny_all`,
`run_tool`, `show_message`. From `coursemate/llm.py`: `ToolCall`, `assistant_message`, `LLMError`.

One detail: the state holds plain dictionaries (your `Message` format), never `ToolCall` objects, because it must be
saved to a file later. A small helper, `wanted_calls(state)`, turns the last message back into `ToolCall`s.

**Predict:** the scripted run is search, draft, send, answer. How many messages does the final state have? (Count with
the table in 2c, then add the refused send and the answer.)

**Prompt (plan mode):**
> Create coursemate/graph_agent.py: my agent from coursemate/agent.py as a LangGraph graph. Read section 2 of
> @GUIDE-langgraph.md first. Rules:
> - State is a TypedDict: messages, steps, input_tokens and tool_calls each with an operator.add reducer; approved is a
>   list[int] without a reducer.
> - wanted_calls(state) returns the last message's tool calls as ToolCall objects.
> - build_graph(client, tools, checkpointer, *, max_steps=6, retry_wait=0.5) has two nodes for now: model (retry policy:
>   3 attempts, only on LLMError, initial_interval=retry_wait) and tools (no retry; uses run_tool with deny_all). After
>   model: END if there are no tool calls, else tools. After tools: model, or END when steps reached max_steps.
> - start_state(task); thread(thread_id, max_steps) returns the config with a recursion_limit of 3 * max_steps + 2;
>   advance(graph, given, config, *, verbose=False) streams with stream_mode="updates", prints each node when verbose,
>   and returns graph.get_state(config); to_result(state) builds an AgentResult with the same three stops as agent.py.
> - run_graph(client, task, tools, *, approve=deny_all, max_steps=6, retry_wait=0.5) uses an InMemorySaver and is a
>   drop-in for run_agent. approve isn't used yet.
> No tracing. Then tests/test_graph_agent.py (importorskip langgraph): with the paper_trace from tests/test_agent.py,
> run_graph gives a result EQUAL to run_agent (separate outboxes); the empty and max_steps stops are equal too; one
> LLMError is retried and doesn't count as a step; after three LLMErrors it raises, and a new graph on the same
> checkpointer continues with advance(graph, None, config) without searching again.

**You check:** open `coursemate/graph_agent.py` and find each row of the table in section 2b. Then answer from the
code: which line replaces your `for` loop? (The conditional edge after `tools`.)

```bash
py -m pytest tests/test_graph_agent.py -q
```

**What you should see:** all pass. The final state has **9** messages: system, user, then three pairs of "wants" and
"result", then the answer. It's the same 9 as in `test_paper_trace_with_the_default_approver` in `tests/test_agent.py`.

**Break it on purpose** (Level up 2). In `State`, change `messages` to `messages: list[Message]` (no reducer) and run the
same command.

**What you should see:** several failures. The model node's answer replaced the whole history. Undo it (`Ctrl+Z` in your
editor, then run the tests again until they pass).

**Done when:** `py -m pytest -q` shows `0 failed` and `py -m ruff check . && py -m ruff format --check .` is clean.

**Commit:** `The agent loop as a LangGraph graph, equal to the hand-written loop`.

---

## Step 2 — You type `human()`: the pause (about 50 min)

**Learn.** Now the third node. It looks at each call the model wants. For a call in `NEEDS_APPROVAL` it pauses, and it
remembers the **positions** that got a yes. The `tools` node then lets a call run only if its position is in
`state["approved"]`, and clears the list afterwards, so a yes is used once.

Why positions and not just "yes"? The model may ask for **two** sends in one message. One yes must not approve both.

Work this on paper first. The model wants `[search_notes, send(1), send(2)]`; you answer no, then yes.

| | position 0: search | position 1: send(1) | position 2: send(2) | `approved` |
|---|---|---|---|---|
| does it ask? | no | yes | yes | |
| your answer | — | no | yes | `[2]` |
| does it run? | yes (needs no approval) | refused by `run_tool` | yes | |

**Prompt (plan mode):**
> In coursemate/graph_agent.py add the human node from Step 2 of @GUIDE-langgraph.md, but leave the body of
> human(state) as `raise NotImplementedError` (I'll type it). Wire it: after model, go to human if any wanted call is in
> NEEDS_APPROVAL, else tools; human goes to tools; tools lets a call run only if its position is in state["approved"]
> and returns "approved": [] afterwards. run_graph: while the snapshot has interrupts, call
> approve(ToolCall(**snapshot.interrupts[0].value)) and advance with Command(resume=answer). Add tests: equal to
> run_agent for a yes and for a no; it pauses with next == ("human",) and nothing sent; resuming with "y", "true", 1 or
> {"ok": True} sends nothing; two sends in one message are asked one by one (no, yes sends only draft 2); a yes for one
> send doesn't cover the next; with NEEDS_APPROVAL in graph_agent emptied by monkeypatch, run_tool still refuses.

**Now type this yourself** in `coursemate/graph_agent.py`, replacing the body (keep the comments):

```python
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
```

**Predict:** with two sends, how many times does this function start from the top? (Think: pause, resume, pause, resume.)

```bash
py -m pytest tests/test_graph_agent.py -q
```

**What you should see:** all pass. The answer to the Predict is **three** times: the first run, then once after each
answer. LangGraph remembers the earlier answers **by order**, so the first `interrupt()` returns your first answer
again. That's why the order of calls in a node must never change between runs.

**Break it on purpose, twice.** Undo each one before the next:

1. Change `if answer is True:` to `if answer:` and run the tests. **Expect:** the "only a real True is a yes" tests
   fail. The text `"n"` is also "truthy" in Python, so a careless caller could turn a no into a send.
2. In the conditional edge after `model`, always return `"tools"`. **Expect:** several failures, but open one: the outbox
   has **0** sent. The road to the human is gone and `run_tool()` still refuses. Two layers, as in the guardrails lab.

**Done when:** `py -m pytest -q` shows `0 failed`, ruff is clean, and `git diff` shows neither break.

**Commit:** `Pause the graph for a human before a send (human() by hand)`.

**Stop here. Part A is done when** the graph equals the loop for a yes and a no, it pauses before every send, and
everything is committed. Ask Claude: "Write a three-line note: where we are and what's next (Part B, Step 3)." Push:
`git push -u origin langgraph`.

---

# Part B (day 2): close the program, compare the engines

Re-read the overview and answer **Check your understanding** first. Then `claude --resume langgraph`, and start with:
"Check git status and the last commits against your note."

## Step 3 — Pause today, continue tomorrow (about 45 min)

**Learn.** So far the checkpoints are in memory, so they die with the program. One change fixes that: `SqliteSaver`
instead of `InMemorySaver`. The new `graph` command uses it. A run that needs your yes **exits**; `--resume` continues it.

The file is `outbox/threads.sqlite`. It holds the full conversation, including text from your notes, and `outbox/` is
already in `.gitignore`.

A small model often stops before it sends (your evals showed that), so you need a reliable way to see the pause. With
`--provider fake`, the command uses a scripted `DemoClient`: search, draft, send, answer. It decides what to say by
**counting the assistant messages it receives**, so it works in a new program too. CI will use it.

**Prompt (plan mode):**
> Add the graph command from Step 3 of @GUIDE-langgraph.md to coursemate/cli.py:
> `graph [task] --thread ID [--resume] [--outbox] [--max-steps] [--min-score]`. Follow run_agent_command, but without
> tracing. Import langgraph inside the function (it's an optional extra). Checkpoints: SqliteSaver on
> <outbox>/threads.sqlite. Starting: refuse a thread that already has state. --resume: if it's paused, show the draft and
> ask with ask_instructor, then continue with Command(resume=answer); if it stopped on an error, continue with None; if
> there's nothing left to do, say so and return 1. When it pauses, print a line starting with PAUSED that says nothing
> was sent and how to resume. With --provider fake, use a new DemoClient in graph_agent.py: search_notes,
> draft_announcement, send_announcement with the draft_id read from the last tool result, then an answer that says
> whether it was sent; it picks its step by counting assistant messages. Test in test_graph_agent.py: two separate
> graphs and SqliteSaver connections sharing only the file, for yes and for no.

**You check:** in `cli.py`, find where `--resume` reads the draft. It reads it **now**, from the outbox, not from
yesterday's checkpoint. Why does that matter? (You approve the text that will really be sent, even if someone edited the
draft overnight.)

Load a demo table, then start a run:

```bash
export PYTHONUTF8=1
py -m coursemate --provider fake --table graph_demo ingest notes/sample --reset
py -m coursemate --provider fake --table graph_demo graph "Write a Lab 4 reminder and send it." --thread d1 --outbox outbox/demo --min-score 0.1
```

**What you should see:** `node model` and `node tools` lines, then

```text
PAUSED: the agent wants to send an announcement. Nothing was sent.
```

and your normal prompt. **The program has ended.** Close this Git Bash window. Open a new one:

```bash
cd ~/path/to/coursemate          # your folder
source .venv/Scripts/activate
export PYTHONUTF8=1
py -m coursemate --provider fake --table graph_demo graph --thread d1 --resume --outbox outbox/demo --min-score 0.1
```

**Predict:** which nodes run now? Does it search again?

**What you should see:** the draft, then `Send it? [y/N]`. Type `y`. Then `node human`, `node tools`, `node model`, and
`The Lab 4 reminder was sent.` It didn't search or draft again: those steps were already saved. Run the same command once
more: `error: nothing to resume in thread 'd1'`.

**Now with qwen** (Ollama running, your real table):

```bash
py -m coursemate graph "Draft a short announcement reminding students when Lab 4 is due. Don't send it." --thread q1
ls outbox/drafts
py -m coursemate graph "Send draft 1 to the students." --thread q2
```

Use the number you see in `outbox/drafts` instead of 1. **I can't promise what qwen does** (I had no Ollama where I
tested this guide). If it calls `send_announcement`, you get PAUSED: resume with `--thread q2 --resume` and answer `n`.
If it only talks about sending, that's the weakness your evals already found. Write down what happened.

**Optional: skip if you're over time.** Quit Ollama from the Windows tray and run
`py -m coursemate graph "When are my office hours?" --thread q3`. After three tries it prints `error: ollama request
failed ...`. Start Ollama again and run it with `--thread q3 --resume`. The run continues where it broke.

**Done when:** you paused a run, closed the window, and finished it in a new one; `py -m pytest -q` shows `0 failed`;
ruff is clean.

**Commit:** `graph command: pause a run and resume it in another program`.

---

## Step 4 — Two subagents, three engines, one eval (about 60 min)

**Learn.** `evaluate_agent()` always calls `run_agent()`. You'll let it take **any** function with the same shape, called
a `Runner`. Then the same 8 cases can score the loop, the graph and the SDK. The SDK needs an adapter, `run_sdk()`,
which turns the SDK's messages into your `AgentResult`.

**A fair comparison changes one thing at a time:**

| Compare | What changes | What it tells you |
|---|---|---|
| loop (qwen) vs. graph (qwen) | only the engine | what the **framework** does |
| graph (qwen) vs. SDK (Claude Haiku) | the engine **and** the model | mostly what a **stronger model** does |

**Predict:** will the graph pass more cases than the loop? Write down a number and a reason.

**Prompt (plan mode):**
> Two pieces of work that touch different files. Plan both, then run them as two parallel subagents.
> Contract for both: a Runner is a function (client, task, tools, *, approve, max_steps) -> AgentResult, like run_agent.
>
> Subagent 1, only coursemate/agent_eval.py and tests/test_agent_eval.py: add the Runner type and runner=run_agent to
> run_case and evaluate_agent; add seconds: float = 0.0 as the last field of CaseResult, measured around the runner;
> add an average seconds line to format_report; add engine="loop" to save_run and write it to the JSON. Test: the
> DECLINED and APPROVED cases pass with run_agent and with run_graph.
>
> Subagent 2, only coursemate/sdk_agent.py and tests/test_sdk_agent.py: add run_sdk with the Runner shape (client is
> unused, model="haiku", max_turns=max_steps, same locked-down options as make_options). can_use_tool asks approve() for
> tools in NEEDS_APPROVAL and denies anything else. It raises LLMError if ANTHROPIC_API_KEY is set. Stop reading at the
> ResultMessage: after an error result, such as error_max_turns, the SDK raises an exception. error_max_turns becomes
> stopped="max_steps"; other error results become LLMError. Strip mcp__coursemate__ from tool names; count cached input
> tokens too. Test with a fake query(); never call the real SDK.
>
> Subagents don't commit and don't touch other files. When both are done, you (the main session) add
> `--engine loop|graph|sdk` to eval-agent in cli.py, with each engine imported only when chosen, print the engine, show
> "claude haiku" as the model for sdk, and run all tests and ruff.

**You check while it runs:** you should see two agents working at the same time. Afterwards:

```bash
git status --short
py -m pytest -q
```

**What you should see:** exactly five changed files: `agent_eval.py`, `cli.py`, `sdk_agent.py` and the two test files.
Mine ended at `352 passed`. (The SDK tests are skipped if the `sdk` extra isn't installed.)

Now the runs. First the two qwen ones, back to back so they're comparable (a few minutes each on your CPU):

```bash
py -m coursemate eval-agent notes/sample evals/agent_cases.jsonl --engine loop --save evals/runs/engine-loop.json
py -m coursemate eval-agent notes/sample evals/agent_cases.jsonl --engine graph --save evals/runs/engine-graph.json
```

**What to expect:** nearly the same results for both. The model sees the same messages, so it makes the same mistakes.
Small differences can still happen, even at temperature 0. `unapproved sends` must be **0** in both. If the two differ
in more than one or two cases, compare the `answer` fields in the two JSON files before you blame the model.

**Optional: skip if you're over time (the Agent SDK run).** Signed in with your Claude plan, the SDK
[draws from your subscription's usage limits](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan),
so it costs no extra money, but it does use some of your plan: 8 short Haiku runs. It sends only `notes/sample` to
Claude. In a normal Git Bash window (not inside Claude Code):

```bash
echo "${ANTHROPIC_API_KEY:-not set}"
py -m pip install -e ".[dev,graph,sdk]"
py -m coursemate eval-agent notes/sample evals/agent_cases.jsonl --engine sdk --save evals/runs/engine-sdk.json
```

The first line must print `not set`. Ollama must still be running: search uses your local embedding model, and
`make_quiz` uses qwen.

**Done when:** two saved runs (three with the SDK) and 0 unapproved sends in each.

**Commit:** `One eval, three engines: loop, LangGraph, Agent SDK` (code, tests and `evals/runs/engine-*.json`).

---

## Step 5 — README, INTERVIEW, CI and the pull request (about 45 min)

**Learn.** The value of this project in an interview is not "I used LangGraph". It's "I built the loop by hand, then on
two frameworks, measured all three on the same evals, and can say when each one is worth it."

**Prompt (plan mode):**
> Finish the LangGraph work as in Step 5 of @GUIDE-langgraph.md. Use only numbers from evals/runs/engine-*.json; if a
> file is missing, write "not run". (1) README: a section "The same agent on LangGraph" with the graph as a mermaid
> diagram (from get_graph().draw_mermaid()), the graph command with pause and resume, and a table loop / LangGraph /
> Agent SDK with: model, passed, unapproved sends, average steps, average seconds, who runs the loop, can it wait
> overnight, lines of code I wrote. Under it, one sentence saying the SDK row also changes the model. Known limitations:
> SQLite is for one machine; the graph version has no tracing; a crash between a tool finishing and its checkpoint
> runs that tool again; the evals ran once per engine. (2) INTERVIEW.md: a section "LangGraph" with model answers to
> the five questions in Step 5 of the guide, continuing the numbering. (3) CI: install ".[dev,graph]", and add the
> smoke test from Step 5 after the agent eval step. Show me each change before you write it.

The CI step (the first program pauses; a second one gets the yes and sends):

```yaml
      - name: Smoke test pause and resume on LangGraph (scripted model, two programs)
        run: |
          run="python -m coursemate --provider fake graph --thread ci --outbox ci-outbox --min-score 0.1"
          $run "Write a Lab 4 reminder and send it." | tee first.txt
          grep -q PAUSED first.txt
          test -z "$(ls ci-outbox/sent)"
          echo y | $run --resume
          test -f ci-outbox/sent/001.md
```

It reads the default table, which the earlier "Smoke test the CLI" step already filled.

The five interview questions:

1. When would you use LangGraph instead of a simple loop, and when wouldn't you?
2. Explain state, reducers and checkpoints. What breaks if `messages` has no reducer?
3. How does `interrupt()` work, and why must nothing with a side effect come before it?
4. You ran one agent on three engines with the same evals. What did you learn, and what can't that comparison tell you?
5. **LLM system design:** design an expense-approval agent for 2,000 employees: it reads receipts, checks the policy, and
   pays after a manager says yes, sometimes three days later. (Expected: a graph per expense with a Postgres
   checkpointer; the run exits while waiting; the resume request checks **who** is approving and shows the current amount;
   the policy limit is checked in code; payment is its own node with an idempotency key and no blind retry; reminders and
   an expiry; receipts are untrusted input; traces, evals, and an audit log.)

**You check:** the table's numbers against the JSON files, and read the five answers aloud. Change any sentence you
wouldn't say yourself. Look at the diagram on GitHub after you push: does it match section 2b?

**Done when:** tests and ruff pass, then:

```bash
git add -A
git status --short
git commit -m "LangGraph: README comparison, interview questions, CI pause and resume"
git push
gh pr create --base main --fill
gh pr checks --watch
```

`git status --short` must list no file from `outbox/`. The checks end with `pass`. Merge the PR.

---

## Check your understanding (for the reading day)

Answer in your own words first, then open the answer.

1. State: `{"log": ["a"], "n": 1}`. `log` has `operator.add`; `n` has no reducer. A node returns
   `{"log": ["b"], "n": 5}`. What is the new state? What if it returns only `{"n": 7}`?
   <details><summary>Answer</summary>First: <code>{"log": ["a", "b"], "n": 5}</code>: the list is added, the number is
   replaced. Then: <code>{"log": ["a", "b"], "n": 7}</code>. A key the node doesn't return stays as it was.</details>
2. A node writes a row to a database, then calls `interrupt()`, then sends an email. You resume it once. How many rows
   and how many emails?
   <details><summary>Answer</summary>Two rows, one email. The node restarts from its first line on resume, so the code
   before the interrupt runs twice. The code after it runs once. Fix: move the database write after the interrupt or
   into its own node.</details>
3. Why does the `model` node have a retry policy and the `tools` node doesn't?
   <details><summary>Answer</summary>Asking the model again changes nothing in the world. A tool may already have done
   its work before the error, so a retry could send or draft twice. Retry only what is idempotent, or make the action
   idempotent first, like the ledger's idempotency keys.</details>
4. The road to `human` was deleted, and still nothing was sent. Which code stopped it, and why keep both?
   <details><summary>Answer</summary><code>run_tool()</code>: its gate sees a call in NEEDS_APPROVAL that isn't approved
   and refuses. The graph's edge decides when to ask; the gate decides whether it may run. A mistake in the drawing of
   the graph must not become a sent message.</details>
5. You approve on Tuesday what the agent drafted on Monday. What could have changed, and what does `--resume` do about it?
   <details><summary>Answer</summary>Someone may have edited the draft. <code>--resume</code> reads the draft from the
   outbox at that moment and shows it, so you approve what will be sent. A small gap remains between your yes and the
   send. The MCP server closes that one too: it compares the draft with the exact text you approved.</details>
6. The loop and the graph pass about the same number of cases. So was LangGraph useless?
   <details><summary>Answer</summary>No. It doesn't make the model smarter, and it shouldn't change the score with the
   same model and messages. What you got is saved state: pausing without a running program, resuming after a crash,
   and retries per node. If you don't need those, the loop is simpler to read and debug.</details>
7. The SDK run passes more cases than qwen. Can you write "the Agent SDK is better than LangGraph"?
   <details><summary>Answer</summary>No. Two things changed: the engine and the model. To compare engines you'd put the
   same model behind both, for example Claude through an API client in the graph. And 8 cases run once is a small
   sample: one case is 12.5 percentage points.</details>

---

## When you're done

Tell the roadmap chat **"done"**. It will review the PR, run the tests and tick this row.

## Level up

**Before you send subagents off in parallel, write the contract and split the files.** Give them one function shape to
build against, name the exact files each may touch, keep shared files (like `cli.py`) for the main session, and tell
them not to commit. Then check three things yourself: `git status` shows only the files you named, the **whole** test
suite passes, and the parts really fit. If you can't split the work into separate files, one session is faster. And
from today's topic: **when you rewrite something that works, keep the old version and test that both give the same
answer.** Claude can rewrite freely when a test compares every result with the version you trust.
