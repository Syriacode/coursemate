# Phase 6 Thu — CourseMate web app in React + TypeScript (step-by-step guide)

> Read the **Project overview** first, on its own, before you open a terminal. It teaches today's ideas with small
> examples you can work out on paper. The steps start at Step 0.
>
> **Two days.** **Part A** (day 1, Steps 0–2, about 2–2.5 hours): you replace the old chat page with a React app that
> streams answers, shows sources in a side panel and lists your conversations. **Part B** (day 2, Steps 3–5, about
> 2–2.5 hours): "Log in with GitHub", one real-browser test, and CI. On day 2, re-read this overview and answer
> **Check your understanding** at the end **before** you start Part B.
>
> Size cap: 6 steps, one function you type by hand (`chatReducer()`), one new tool (**React**), one big idea (**the
> page is a function of the state**). The login in Part B is new too, so it gets its own paper example in 2f.

---

## Project overview

### 1. What you've built so far (in plain words)

- **RAG (Nov 11–12).** A question is turned into numbers (an embedding), Postgres finds the closest pieces of your
  notes, and the model answers from those pieces only, with citations such as `[1]`.
- **The API (Nov 16), `coursemate/api.py`.** `POST /api/chat` streams the answer as **server-sent events (SSE)**: small
  text blocks named `session`, `token` (a few letters each), and at the end `done` or `error`.
- **The check, `check_reply()` in `coursemate/chat.py`.** It can only run when the whole answer is there. If it fails,
  `done` carries `found: false` and the text "I don't know...". The page must then **take back** the words it showed.
- **The page, `coursemate/static/index.html`.** About 230 lines of plain JavaScript. It works, but it has no tests,
  no types, no conversation list, and anyone who can reach the server can use it.
- **Sessions, `coursemate/sessions.py`.** The last 5 turns of each conversation, in the server's memory.

### 2. The ideas you need today (work these on paper)

#### 2a. The page is a function of the state

Your old page **changes the page by hand**: `textDiv.textContent += data.text`, `addLine(...)`, `classList.add("idk")`.
Every new feature adds more places that must stay in agreement.

React turns it around. You keep one value, the **state**. You write a function that says what the page looks like for a
given state. When the state changes, React calls your function again and updates only what is different.

```text
 state { count: 2 }  ──▶  <button>Clicked 2 times</button>
 state { count: 3 }  ──▶  <button>Clicked 3 times</button>      you never touch the button yourself
```

A **component** is such a function. A **hook** (`useState`, `useReducer`, `useEffect`) is how a component keeps state
or talks to the outside world.

#### 2b. The reducer: state + what happened = new state

You met reducers last week in LangGraph: a rule for merging a change into the state. It's the same idea here. Our
state is a list of turns, and `chatReducer(state, action)` returns the next state. Follow it on paper:

| What happened (action) | `answer` | `status` |
|---|---|---|
| `asked` "Late penalty?" | `""` | streaming |
| `token` "Lose" | `"Lose"` | streaming |
| `token` " 10%" | `"Lose 10%"` | streaming |
| `done`, found **true**, "Lose 10% [1]." | `"Lose 10% [1]."` | answered |
| *or instead* `done`, found **false** | `"I don't know."` | unknown |

Look at the last two rows. `token` **adds**. `done` **replaces**. That one word is how the page takes words back.

#### 2c. Never change the old state; make a new one

React decides whether to redraw by asking "is this a **different object**?" On paper:

```text
 state.turns.push(turn)                      same list, changed inside  → React may not notice
 { ...state, turns: [...state.turns, turn] } a new object, a new list   → React redraws
```

`...` (spread) copies everything from the old one. In development, React's **StrictMode** also calls your reducer
**twice** with the same state. A clean reducer gives the same result twice, so you see nothing. A reducer that
changes its input adds each word twice. **Predict:** what would "Late projects" look like? You'll see it in Step 1.

#### 2d. TypeScript: the list of everything that can happen

TypeScript is JavaScript plus types, checked before the code runs. Today's most useful type is a **union**:

```ts
type Action =
  | { type: 'token'; text: string }
  | { type: 'error'; message: string }
```

Inside `case 'token':` TypeScript knows there is a `text`. Write `action.message` there and the build fails. It's what
Pydantic does for you in Python, with one difference: TypeScript checks your **code**, not the data that arrives.

#### 2e. Two servers while you develop, one when you ship

```text
 DEVELOP   browser ─▶ Vite :5173 (your .tsx files, updates as you save)
                        └─ /api and /auth are passed on ("proxy") ─▶ Python :8000

 SHIP      npm run build ─▶ coursemate/static/ (plain HTML, CSS, JS)
           browser ─▶ Python :8000 (serves those files AND the API)     no Node needed
```

#### 2f. "Log in with GitHub" (needed on day 2)

The goal: your server learns "this browser belongs to GitHub user Syriacode" **without ever seeing the password**. It's
like a coat check. GitHub gives the browser a numbered ticket (the **code**); only your server, which also knows a
secret, can swap the ticket for the coat (the **token**).

```text
 1. browser  ─ GET /auth/login ─────────▶ your server     makes a random "state", puts it in a cookie
 2. browser  ◀─ go to github.com?...state=R7 ─
 3. you press "Authorize" on GitHub's own page
 4. browser  ─ GET /auth/callback?code=ABC&state=R7 ─▶ your server    is it the state from the cookie?
 5.                       your server ─ code + SECRET ─▶ GitHub ─ token ─▶ your server
 6.                       your server ─ "who is this?" + token ─▶ GitHub ─ "Syriacode" ─▶ your server
 7. browser  ◀─ signed cookie: user=Syriacode ─        the token is thrown away
```

**Why `state`?** Mallory starts a login herself, stops after step 3, and sends you **her** link:
`/auth/callback?code=MALLORYS&state=X9`. Without a check, you're now logged in **as Mallory**, and your questions land in
her account. With the check: your cookie holds no `X9`, so the server refuses.

**Three more words that belong here:**

- **PKCE** ("pixy"): the server sends GitHub a **hash** of a random string in step 2 and the string itself in step 5.
  A stolen code is useless without the string. GitHub strongly recommends both `state` and PKCE.
- **Authentication vs. authorization:** *who are you?* vs. *are you allowed?* Everyone on earth can have a GitHub
  account, so step 6 is not enough. You also need a list of allowed users.
- **OAuth 2.0 vs. OpenID Connect (OIDC):** OAuth is about **access** (a token). OIDC adds **identity**: a signed **ID
  token** that says who logged in. Google and Microsoft do OIDC.
  [GitHub doesn't issue ID tokens](https://docs.github.com/en/apps/github-authentication-discovery-endpoints), so we ask
  its API in step 6 instead. So say "OAuth 2.0" about this project, not "OIDC".

### 3. What we'll build (the parts and how they fit)

```text
 ┌ Conversations ─┬──────── Chat ─────────┬── Sources ──────┐
 │ New            │ What is the penalty?  │ [1] syllabus.md │
 │ Late penalty?  │ Lose 10% per day (1)──┼▶ "Labs and      │
 │ Office hours?  │ [ ask...      ] Send  │  projects lose" │
 └────────────────┴───────────────────────┴─────────────────┘
 api.ts ─ SSE events ─▶ chatReducer() ─ new state ─▶ components draw it
```

| File | What it is |
|---|---|
| `web/src/types.ts` | `Turn`, `ChatState`, `Action`: the shapes everything shares |
| `web/src/chat.ts` | `chatReducer()`: **you type this one** |
| `web/src/sse.ts` | `readSse()`: your `sse_data()` from `coursemate/sse.py`, in TypeScript |
| `web/src/api.ts`, `web/src/useChat.ts` | calls to the server; the hook that connects them to the reducer |
| `web/src/components/` | what you see: conversations, turns, question box, sources |
| `coursemate/auth.py` (day 2) | the login: `/auth/login`, `/auth/callback`, `/auth/logout` |
| `tests/demo_server.py` | CourseMate with a fake model and a fake GitHub; no Postgres, no Ollama |

### 4. How we'll test it

- **Vitest** (fast, no browser): the reducer with the numbers from 2b; `readSse()` with the bytes cut at **every**
  position; components with a fake network.
- **pytest:** the login with a fake GitHub, and one rule: Grace can never open Ada's conversation.
- **Playwright** (one test, real browser, real Python server): log in, ask, click a source, reload, log out.
- **You and Claude**, looking at the page. Some bugs pass every test. You'll make one.

### 5. New words (short definitions)

- **Node.js / npm:** runs JavaScript outside a browser / its package installer (like Python and pip). `package.json` is
  `pyproject.toml`; `package-lock.json` records exact versions; `node_modules/` is `.venv/`.
- **Vite:** the development server and build tool. **JSX / `.tsx`:** HTML-like syntax inside TypeScript.
- **Props:** a component's arguments. **Render:** calling the component function to get the page.
- **AbortController:** a cancel switch for a `fetch`. **jsdom:** a pretend browser for tests, without layout or colors.
- **End-to-end (e2e) test:** drives the whole app the way a person does.
- **XSS:** an attack where text (a note, a model answer) runs as code in your page. React shows `{text}` as plain text.
- **Session cookie:** a small value the browser sends with each request. Ours is **signed** (can't be changed) but not
  encrypted (can be read), and `HttpOnly` (JavaScript on the page can't read it).

### 6. Today's Claude Code technique: show Claude what you see

Tests can't see that a button fell off the screen. A screenshot can. Press `Win+Shift+S`, select the area, then press
**`Alt+V`** in Claude Code (on Windows it's [Alt+V, not Ctrl+V](https://code.claude.com/docs/en/common-workflows)). You
see `[Image #1]`. A good bug prompt has three parts: the **picture**, what you **expected**, and what you **did** just
before. Ask for the cause before the fix.

### 7. Production (interviewers will ask)

- A company uses its own identity provider (Okta, Microsoft Entra) over OIDC. Your code keeps the same shape.
- Sessions would live in Postgres or Redis, so a restart loses nothing and several servers can share them.
- Your AWS deploy is not changed today. A public login needs HTTPS and its own GitHub OAuth app.

### 8. Time

| Part | Steps | Real time (about) |
|---|---|---|
| A (day 1) | 0 get ready and a toy, 1 the state (you type it), 2 the page | 2–2.5 h |
| B (day 2) | 3 login on the server, 4 login for real, 5 browser test, CI, README, PR | 2–2.5 h |

Money: $0. Everything is open source, and a GitHub OAuth app is free.

---

## How to use this guide with Claude Code

Every step has **Learn**, **Predict** (write your guess first), **Prompt** (type into Claude Code in **plan mode**,
`Shift+Tab` until you see `⏸ plan mode on`; read the plan and ask "why?"), **You check**, **Done when** and
**Commit**. Python is `py` on your machine; inside Claude Code type `!py -m pytest`. Each new Git Bash window needs
`source .venv/Scripts/activate` in the `coursemate` folder.

My test counts are from my own solution. Yours will differ by a few; what matters is `0 failed`.

---

# Part A (day 1): a React page that streams

## Step 0 — Get ready, and a two-button toy (about 30 min)

**Learn.** Before the real page, a toy with two buttons. One counts in a normal variable, one in React state.

Start from a `main` that has your LangGraph work. If PR #9 is still open, merge it first:

```bash
gh pr view 9 --json state,title
gh pr merge 9 --merge        # only if the line above says OPEN
git switch main
git pull
git status --short
git switch -c web
docker compose up -d
source .venv/Scripts/activate
py -m pytest -q
node -v
```

**What you should see:** `git status --short` prints nothing; the tests end with `0 failed` (write your number down);
Node prints `v22.12` or higher, or `v24`. If it's older or missing: `winget install OpenJS.NodeJS.LTS`, then open a
new Git Bash window.

Create the web app in a new folder `web/`:

```bash
npm create vite@latest web -- --template react-ts --no-interactive
cd web
npm install
npm install -D vitest jsdom @testing-library/react @testing-library/user-event
npm run dev
```

If npm asks "Ok to proceed?", type `y`. **What you should see:** `Local: http://localhost:5173/`. Leave it running.

**The toy.** Replace everything in `web/src/App.tsx` with:

```tsx
import { useState } from 'react'

let plain = 0

export default function App() {
  const [count, setCount] = useState(0)
  return (
    <>
      <button onClick={() => { plain = plain + 1 }}>plain: {plain}</button>
      <button onClick={() => setCount(count + 1)}>state: {count}</button>
    </>
  )
}
```

**Predict:** open http://localhost:5173. You click `plain` three times, then `state` once. What do the buttons show
after the third click? And after the fourth?

**What you should see:** after three clicks, still `plain: 0`. After the click on `state`: `plain: 3` and `state: 1`.
The variable did change each time, but nothing told React. `setCount` did, React called `App()` again, and only then
was the new `plain` read.

Stop Vite with `Ctrl+C`, then `cd ..`. Save **this file** as `GUIDE-web.md` in the `coursemate` folder and start a session:

```bash
claude -n web
```

**Prompt (plan mode):**
> Read @GUIDE-web.md (Project overview only). Set up web/ for this project; no features yet. (1) Remove the Vite demo:
> public/, src/assets, App.css, the web README and my toy in App.tsx (show just a heading); the title is CourseMate, no
> favicon file. (2) vite.config.ts: proxy /api and /auth to http://127.0.0.1:8000; Vitest with jsdom, only
> src/**/*.test.ts and .tsx. Add "test": "vitest run". (3) .gitignore: web/node_modules/, web/dist/, web/test-results/,
> web/playwright-report/. (4) CLAUDE.md: add GUIDE-web.md to the Plan section, the commands
> `npm --prefix web test`, `run lint` and `run build`, and these rules: never use dangerouslySetInnerHTML; the reducer
> never changes its input; after changing web/, run its tests, lint and build. Don't touch coursemate/ yet.

**Done when:** you can say why three clicks on `plain` showed nothing, and `npm --prefix web run lint` is clean.

**Commit:** `Add the web guide and an empty React + TypeScript app` (`web/package-lock.json` belongs in the commit).

---

## Step 1 — The state, and you type the reducer (about 45 min)

**Learn.** No page yet. First the part that can be wrong in interesting ways: what happens to the state for each
event. It's plain TypeScript, so its tests take milliseconds.

**Prompt (plan mode):**
> Read sections 2b to 2d of @GUIDE-web.md, @coursemate/api.py and @coursemate/sse.py. In web/src create:
> - types.ts: Source (n, source, heading, score, text), Turn (question, answer, sources, status 'streaming' | 'answered' |
>   'unknown' | 'failed', optional error), ChatState (sessionId or null, turns), and Action, a union: asked(question),
>   session(session_id), token(text), done(found, answer, sources), error(message), opened(sessionId, turns).
> - chat.ts: emptyChat; changeLast(state, change), which returns a copy with only the last turn changed; and
>   chatReducer(state, action) whose body only throws "not written yet" (I'll type it).
> - sse.ts: readSse(body), an async generator of {event, data}; the same rules as sse_data(), and it cancels the reader
>   if we stop early.
> Tests: sse.test.ts cuts one text with an accented letter into two chunks at EVERY byte position and always gets the
> same events. chat.test.ts plays the table in 2b, also: an error keeps the words; the input state is never changed;
> earlier turns stay as they are.

**Now type this yourself** in `web/src/chat.ts`, replacing the body (keep the comment):

```ts
export function chatReducer(state: ChatState, action: Action): ChatState {
  switch (action.type) {
    case 'asked': {
      const turn: Turn = { question: action.question, answer: '', sources: [], status: 'streaming' }
      return { ...state, turns: [...state.turns, turn] }
    }
    case 'session':
      return { ...state, sessionId: action.session_id }
    case 'token': {
      const soFar = state.turns.at(-1)?.answer ?? ''
      return changeLast(state, { answer: soFar + action.text })
    }
    case 'done': // the checked answer REPLACES the streamed words
      return changeLast(state, {
        answer: action.answer,
        sources: action.sources,
        status: action.found ? 'answered' : 'unknown',
      })
    case 'error':
      return changeLast(state, { status: 'failed', error: action.message })
    case 'opened':
      return { sessionId: action.sessionId, turns: action.turns }
  }
}
```

New symbols: `.at(-1)` is Python's `[-1]`. `?.` means "stop here if there's nothing", and `?? ''` means "then use an
empty text".

```bash
npm --prefix web test
```

**What you should see:** all pass (mine: `7 passed`).

**Try the types:** in `case 'token'`, change `action.text` to `action.message` and run `npm --prefix web run build`.
The build stops with an error that `message` does not exist there. Undo it.

**Break it on purpose.** Replace the two lines inside `case 'token'` with these, and **leave them in**:

```ts
      state.turns.at(-1)!.answer += action.text
      return { ...state }
```

**Predict:** which test fails? Then run the tests.

**What you should see:** one failure, the "input state is never changed" test. All the others still pass. Is that one
test being fussy? You'll see on the real page at the start of the next step's check. Commit the **correct** version
first, so undo now (`Ctrl+Z`), run the tests again, and commit.

**Done when:** tests, lint and build pass with the correct reducer.

**Commit:** `Chat state: typed actions, SSE reader, chatReducer by hand`.

---

## Step 2 — The page: stream, sources, conversations (about 60 min)

**Learn.** Now components draw the state. The server needs three small additions: the **text** of each source (for the
side panel), a **list** of conversations, and serving the built page.

You also get a demo server: the real API with a fake model that answers slowly, so you can watch the stream without
Postgres or Ollama. If the question has the word `car`, its reply has no citation, so the check fails.

**Prompt (plan mode):**
> Build the page from section 3 of @GUIDE-web.md.
> Python: (1) done_payload sends each source's text. Turn gets sources (default empty), stored with the answer and returned
> by GET /api/sessions/{id}; the model never sees it. (2) SessionStore.conversations() and GET /api/sessions: session_id and
> title (the first question, 60 characters), newest first, only those with an answer. Keep the title apart from the
> turns, because old turns are dropped. (3) Vite now builds into ../coursemate/static (emptyOutDir), and that folder is
> git-ignored. GET / serves its index.html, or 503 with "run npm run build in web/"; mount /assets. Remove the old page
> from git (git rm --cached) and replace the two tests about it. In pyproject.toml
> package-data must be static/**/*, or the assets folder is left out of the Docker image.
> (4) tests/demo_server.py (run with -m tests.demo_server, --port): create_app with MemoryStore, FakeEmbedder,
> notes/sample, min_score 0.05, and a FakeStreamer that waits 80 ms per word: a question with the word "car" gets a reply
> without a citation, all others a fixed answer that cites [1] twice.
> React: api.ts (typed calls; ask() yields Actions; a stream that ends without done or error becomes an error), useChat.ts
> (useReducer; send, startNew, open; an AbortController so a cancelled answer never writes into another conversation) and
> the components Chat, Conversations, TurnView, Composer, Sources. [n] in an answer is a button that highlights source n.
> Streaming words look grey, because they aren't checked yet. The answer list scrolls and follows the newest words; the
> question box is always visible. Three columns, one column under 800 px. Plain CSS, no UI library.
> App.test.tsx with a fake fetch: a citation click highlights its source; HTML in an answer shows as text; a stream that
> stops early shows an error.

**You check in the code:** open `web/src/components/TurnView.tsx`. Where does "I don't know" get its different look?
(From `turn.status`. No code goes back to change an old line.)

Now look at it. You need two Git Bash windows, both in the `coursemate` folder:

```bash
py -m tests.demo_server        # window 1 (activate the venv first)
npm --prefix web run dev       # window 2
```

Open http://localhost:5173 and ask `What is the late penalty for projects?`, then `What car does the professor drive?`

**What you should see:** grey words arrive one by one and turn dark at the end. Clicking a blue `1` highlights
`syllabus.md` on the right, with its text. For the car question you see words about a red car, and then they're
**replaced** by "I don't know. I couldn't find that in the course notes."

**Now the reducer bug from Step 1.** Put the two bad lines back in `chat.ts`, save, reload the page and ask again.

**What you should see:** `LateLate projects projects lose lose ...` while it streams. At the end the answer looks
**correct**, because `done` replaces everything. In the built app you wouldn't see it at all: StrictMode's second call
happens only in development. That's why this rule has a test. Undo it.

**Show Claude what you see.** In `web/src/index.css`, find the rule for the list of answers (`.turns` in mine) and
delete its `overflow-y` and `min-height` (these make it scroll inside its box). Save, make
the browser window short, and ask the same question six times. The question box slides off the bottom. Now run `npm --prefix web test`: everything still passes. Take a
screenshot (`Win+Shift+S`), then in Claude Code press `Alt+V` and type:

> [Image #1] I asked six questions. I expected the question box to stay at the bottom; it's pushed off the page. Tell me
> the cause first, then fix it. Don't look at git diff.

Did it find your cause? Check with `git diff web/src/index.css`: it should be empty or nearly so.

**Now the real thing.** Stop both windows (`Ctrl+C`), start Ollama, then:

```bash
npm --prefix web run build
py -m coursemate serve
```

Open http://localhost:8000 (port **8000**: Python now serves the page) and ask two questions about your notes. Click
"New conversation", ask another, then open the first one from the list.

**Done when:** `py -m pytest -q` shows `0 failed` (mine: about the same number as in Step 0), ruff is clean, and
`npm --prefix web test`, `run lint` and `run build` pass (mine: 10 tests).

**Commit:** `React page: streaming answers, sources panel, conversation list`.

**Stop here. Part A is done when** the page on port 8000 streams a real answer, its citation opens the right source, and
everything is committed. Ask Claude: "Write a three-line note: where we are and what's next (Part B, Step 3)." Push:
`git push -u origin web`.

---

# Part B (day 2): who are you, and does it all work together?

Re-read section 2f and answer **Check your understanding** first. Then `claude --resume web`, and start with: "Check git
status and the last commits against your note."

## Step 3 — The login, on the server, with a fake GitHub (about 50 min)

**Learn.** All of the login lives in Python. The page only has a link to `/auth/login`. We write it by hand with
`httpx` instead of a library, so you can explain each arrow in 2f.

Three rules decide whether it's safe:

1. **The list decides, not GitHub.** Only names in `COURSEMATE_ALLOWED_USERS` get in.
2. **Every private route asks "who is this?"** through one function, `current_user`. A test lists all `/api/` routes, so
   a new route can't be forgotten.
3. **A conversation has an owner.** Someone else's id gives **404**, the same as an id that doesn't exist. A 403 would
   confirm that it exists.

**Predict:** Grace is logged in and allowed. She guesses the id of Ada's conversation. Which of the three rules stops
her?

**Prompt (plan mode):**
> Add "Log in with GitHub" to the server, as in section 2f of @GUIDE-web.md. New file coursemate/auth.py, httpx only:
> - GitHubLogin (frozen dataclass): client_id, client_secret, allowed (lower-case usernames), base_url
>   (http://localhost:8000), session_secret, github_url, api_url. login_from_env() reads GITHUB_CLIENT_ID,
>   GITHUB_CLIENT_SECRET, COURSEMATE_ALLOWED_USERS, COURSEMATE_BASE_URL and COURSEMATE_SESSION_SECRET: None if both
>   GITHUB_ values are empty, ValueError if only part is set.
> - add_login(app, login, transport=None) adds Starlette's SessionMiddleware (8 hours, SameSite=lax, https_only when
>   base_url is https), GET /auth/login (state + PKCE S256, no scope), GET /auth/callback and POST /auth/logout, and
>   returns the dependency current_user. No login configured: the user is "local". Otherwise 401 unless the cookie's
>   user is on the list, checked on every request.
> - The callback uses the saved state once, compares with compare_digest, and on any problem redirects to
>   /?login=expired, cancelled, failed or not-allowed. GitHub reports a bad code as a 200 without access_token. Never
>   store or log the token.
> - SessionStore methods get owner="local"; a wrong owner is UnknownSession. Every /api route except health uses
>   current_user. Add GET /api/me: user, and login true or false. serve prints whether login is on.
> - itsdangerous goes in the dependencies. conftest.py also hides the GITHUB_ and COURSEMATE_ALLOWED_USERS variables.
> - demo_server gets --login: a fake GitHub on the same server that checks PKCE and always says you are "ada".
> Tests in tests/test_auth.py with httpx.MockTransport, two TestClients as two browsers: full login and logout; 401 on each
> private route, and a check that no /api route is missing from that list; wrong state never contacts GitHub; the
> callback works once and only in the same browser; not on the list; bad code; cancelled; Grace can't list, open or
> continue Ada's conversation; a changed cookie is refused.

```bash
py -m pip install -e ".[dev,graph]"
py -m pytest tests/test_auth.py -q
```

**You check:** in `coursemate/auth.py`, put your finger on each arrow from 2f. Where is the secret used? (Only in the
request from your server to GitHub. It never goes to the browser.)

**Break it on purpose, twice.** Undo each one before the next:

1. In the callback, remove the comparison of the two states (keep "is there a saved one?"). **Expect:** the wrong-state
   test fails. That's Mallory's link from 2f.
2. In `SessionStore.exists()`, stop comparing the owner. **Expect:** the test with Grace and Ada fails. This mistake,
   checking *who* but not *whose*, has a name: **broken object-level authorization**, number 1 on OWASP's API list.

**Done when:** `py -m pytest -q` shows `0 failed` (mine: about 17 more than after Step 2), ruff is clean, and
`git diff` shows neither break.

**Commit:** `Log in with GitHub: OAuth code flow with state and PKCE, allow-list, owned conversations`.

---

## Step 4 — The login, for real (about 40 min)

**Learn.** The page needs very little: ask `/api/me`; on 401 show a link. It has to be a **link**, not a `fetch`: the
whole browser must go to github.com, because that's where you type your password.

**Prompt (plan mode):**
> Add login to web/src/App.tsx: call /api/me once. While waiting show nothing; on 401 a page with a normal link "Log in
> with GitHub" to /auth/login; on any other failure say the server can't be reached; when logged in, show <Chat /> and, if
> login is on, the username and "Log out" (POST /auth/logout). After a failed login the URL has ?login=CODE: show our
> own sentence for each known code, never the text from the URL. Add a test for the 401 case.

First with the fake GitHub:

```bash
npm --prefix web run build
py -m tests.demo_server --login
```

Open http://localhost:8000, click the link, and you're `ada` at once. Look at the server window: you can read all the
steps of 2f as log lines. Stop it with `Ctrl+C`.

**Now the real one.** On github.com: your picture → **Settings** → **Developer settings** → **OAuth apps** → **New OAuth
app** (or "Register a new application"):

| Field | Type exactly |
|---|---|
| Application name | `CourseMate (local)` |
| Homepage URL | `http://localhost:8000` |
| Authorization callback URL | `http://localhost:8000/auth/callback` |

Click **Register application**, then **Generate a new client secret**. GitHub shows the secret once. Open `.env` in your
**editor** (not through Claude; it's git-ignored and denied to Claude Code) and add these lines with your own values:

```text
GITHUB_CLIENT_ID=...
GITHUB_CLIENT_SECRET=...
COURSEMATE_ALLOWED_USERS=Syriacode
COURSEMATE_SESSION_SECRET=...
```

For the last one, paste the output of `py -c "import secrets; print(secrets.token_hex(32))"`. It signs the cookies, so
your login survives a server restart. Then, in a normal Git Bash window with Ollama running:

```bash
set -a; source .env; set +a
py -m coursemate serve
```

If Langfuse isn't running, also type `unset LANGFUSE_SECRET_KEY` before the second line.

**What you should see:** `login: GitHub` in the terminal. On http://localhost:8000: the login page, then GitHub's page
asking to authorize CourseMate, then your username at the top right. **I couldn't test this one part** (it needs your
account); everything up to GitHub's door is tested with the fake one.

**Prove the list works:** stop the server, run `COURSEMATE_ALLOWED_USERS=octocat py -m coursemate serve`, and reload the
page. **Predict** first: are you still logged in? **What you should see:** the login page. Your cookie is still valid,
but the list is checked on every request. Log in again, and the page says your account isn't on the list.

| If you see | It means |
|---|---|
| GitHub: the `redirect_uri` is not associated with this application | the callback URL in GitHub's form isn't exactly the one above |
| "That login attempt expired" every time | you opened `127.0.0.1:8000`; use `localhost:8000` (a cookie belongs to one name) |
| "GitHub did not confirm the login" | wrong client secret in `.env`, or you didn't run `source` again |
| `HTTP 404: unknown session` in a chat | the server restarted and forgot it; click "New conversation" |

**Optional: skip if you're over time.** Run `py -m tests.demo_server`, then `claude --chrome` and:
> Test http://localhost:8000 like a QA person: 8 numbered checks, happy and unhappy paths: a double click on Send, "New
> conversation" while an answer streams, opening another conversation mid-stream, a 2,000-character question, a 400 px
> wide window. Read the console at the end. Report pass or fail for each before you change any code.

**Done when:** you logged in with your real account, `octocat` locked you out, and `git status --short` doesn't show `.env`.

**Commit:** `Login page: Log in with GitHub, log out, clear messages`.

---

## Step 5 — One browser test, CI, README and the pull request (about 50 min)

**Learn.** Every part has its own tests, and the parts could still not fit together. One **end-to-end** test checks the
fit. Only one, because these are slow and break easily. It uses the **built** page, like production.

```bash
cd web
npm install -D @playwright/test
npx playwright install chromium
cd ..
```

**Prompt (plan mode):**
> Finish the web app as in Step 5 of @GUIDE-web.md.
> (1) web/playwright.config.ts: tests in web/e2e, Chromium only, trace kept on failure; webServer starts
> `py -m tests.demo_server --login --port 8123` from the repo folder (`python` when not on Windows). Script "e2e". One
> test: log in, ask, see the answer first as streaming and then as answered, click source 1, reload, reopen the
> conversation from the list, log out. Find things by role and label. No fixed waits.
> (2) CI: a job "web" (Node 24, npm ci, Python 3.12, pip install -e .) that runs lint, unit tests, build, `npx playwright
> install --with-deps chromium` and e2e; the image job also needs web.
> (3) Dockerfile: a first stage node:24-slim that runs npm ci and the build; copy only coursemate/static into the Python
> image, before pip install. .dockerignore: web/node_modules, web/e2e, coursemate/static.
> (4) README: a section "Web app" (develop, build, login setup), a mermaid sequence diagram of the login, and update the
> design decisions and known limitations: conversations are in memory and keep 5 turns; login is OAuth 2.0, not OIDC;
> a copied cookie works until it expires; still no rate limit; the AWS deploy has no login. Remove limitations that are no
> longer true. (5) INTERVIEW.md: a section "Web app" with model answers to the five questions in Step 5 of the guide,
> continuing the numbering. Show me each change before you write it.

```bash
npm --prefix web run build
npm --prefix web run e2e
```

**What you should see:** `1 passed`, in about 5 seconds. To watch it, run `npm --prefix web run e2e -- --headed`.
Always build first: this test sees `coursemate/static/`, not your `.tsx` files.

Check the image too (Docker Desktop is running anyway):

```bash
docker build -t coursemate:web .
docker run --rm --entrypoint sh coursemate:web -c 'find / -path "*coursemate/static/*" -name "*.js" 2>/dev/null'
```

**What you should see:** at least one path ending in `assets/index-....js`. If nothing is printed, the package-data line
from Step 2 is wrong, and the page would be blank in Docker.

The five interview questions:

1. What does "the UI is a function of state" mean, and why must a reducer never change its input?
2. How does your page show an answer that streams, and what happens when the check at the end fails?
3. Walk me through "Log in with GitHub". What do `state`, PKCE and the client secret each protect against?
4. What is the difference between authentication and authorization? Show me both in your code. Is your login OIDC?
5. **LLM system design:** design the web front end and login for a course assistant used by 10,000 students in 50
   courses. (Expected: the university's single sign-on over OIDC; a server-side session in Redis with logout everywhere;
   course membership checked in the **retrieval query**, so a student never gets another course's notes; every
   conversation has an owner; conversations in Postgres; SSE through the load balancer with buffering off and a long
   timeout; rate limits per student; a static front end on a CDN; answers marked as unchecked until the check has run;
   accessibility; traces without names.)

**You check:** read the five answers aloud. Change any sentence you wouldn't say yourself.

**Done when:** everything passes, then:

```bash
py -m pytest -q
py -m ruff check . && py -m ruff format --check .
git add -A
git status --short
git commit -m "Web app: browser test, CI, Docker build stage, README and interview questions"
git push
gh pr create --base main --fill
gh pr checks --watch
```

`git status --short` must not list `.env`, `node_modules` or `coursemate/static`. If `npm ci` fails in CI because
the lock file is out of step, run `npm --prefix web install` and commit `web/package-lock.json`. Merge when the checks pass.

---

## Check your understanding (for the reading day)

Answer in your own words first, then open the answer.

1. The state is `{turns: [{answer: "Lose", status: "streaming"}]}`. The actions `token " 10%"` and then
   `done found=false "I don't know."` arrive. What is the answer after each?
   <details><summary>Answer</summary><code>"Lose 10%"</code>, then <code>"I don't know."</code>. A token adds; done
   replaces. That's how the page takes back words that failed the check.</details>
2. Your reducer does `state.turns.push(turn); return state`. What goes wrong?
   <details><summary>Answer</summary>It returns the same object, so React thinks nothing changed and may not redraw. In
   development StrictMode also calls it twice, so the turn would be added twice.</details>
3. A note contains `<img src=x onerror=...>` and the model repeats it. Why does nothing happen on your page?
   <details><summary>Answer</summary>React puts <code>{text}</code> on the page as plain text, so you see the characters.
   Only <code>dangerouslySetInnerHTML</code> would run it, and the project's rules forbid it.</details>
4. Mallory sends you a callback link with her own valid code. Which check stops it, and what would happen without it?
   <details><summary>Answer</summary>The <code>state</code> check: your cookie doesn't hold the state in her link.
   Without it you'd be logged in as Mallory, and she could read what you ask.</details>
5. You remove Grace from the allow-list. Her cookie is valid for 6 more hours. Can she still ask questions?
   <details><summary>Answer</summary>No. The cookie says who she is; the list says whether she may, and
   <code>current_user</code> checks it on every request. (The list is read at start-up, so restart the server.)</details>
6. Why does Grace get 404 for Ada's conversation and not 403?
   <details><summary>Answer</summary>403 means "it exists, but not for you", which already tells her something. 404 looks
   the same as an id that was never used.</details>
7. All unit tests pass, but the page is blank in Docker. Name one cause no unit test can see.
   <details><summary>Answer</summary>The built files aren't in the image, for example because package-data doesn't
   include the <code>assets</code> folder. Unit tests run from the source folder, where the files are.</details>

---

## When you're done

Tell the roadmap chat **"done"**. It will review the PR, run the tests and tick this row.

## Level up

**For anything a person looks at, give Claude the picture, what you expected and what you did, and ask for the cause
before the fix.** Paste a screenshot with `Alt+V`, or drag the file into the terminal. "The layout is broken" makes
Claude guess from the CSS; a picture shows it the box that left the screen. Then ask yourself whether a test could have
caught it. If yes (a word shown twice), write the test. If no (a color, a layout), look at the page yourself before each
merge, at one wide and one narrow size.
