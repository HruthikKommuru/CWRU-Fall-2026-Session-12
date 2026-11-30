# Session 12 · Web Chat and LangSmith

TrailMix support now has a React chat page, refund approval buttons, and LangSmith traces. The agent still uses Session 11's four tools, prompts, models, and refund checks. TrailMix orders and refunds are fictional; no real money moves.

## Setup

Use **Python 3.13** and **Node 24 LTS** (verified with Node 24.12.0). Fork this repository, then clone your copy:

```bash
git clone https://github.com/YOUR-USERNAME/CWRU-Fall-2026-Session-12.git
cd CWRU-Fall-2026-Session-12
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
cd frontend
npm install
cd ..
```

On Windows PowerShell, create the environment with `py -3.13 -m venv .venv`, activate it with `.\.venv\Scripts\Activate.ps1`, and copy the key template with `Copy-Item .env.example .env`. The remaining Python and npm commands are the same. In Command Prompt, activate with `.venv\Scripts\activate.bat`.

Enter `GOOGLE_API_KEY` and `PINECONE_API_KEY` in the root `.env` file. Create the environment and copy the template only once. In each new terminal, return to the repository root and activate the existing environment. Run `deactivate` when finished.

Session 10 must already contain Pinecone index **trailmix-handbook**, namespace **heading-800**. Searches still use **k = 4**. If the namespace is empty, run `python chatbot.py --ingest` in the Session 10 repository first. Session 12 only reads the index; it never re-ingests or changes it.

The models remain `google_genai:gemini-embedding-001` and `google_genai:gemini-3.7-flash`. Model and search settings are in `backend/config.py`. Live calls consume quota and may incur charges.

## Start the app in two terminals

In terminal 1, at the repository root:

```bash
source .venv/bin/activate
python -m uvicorn backend.api:app --host 127.0.0.1 --port 8000
```

On Windows, use `.\.venv\Scripts\Activate.ps1` for the first line.

In terminal 2:

```bash
cd frontend
npm run dev
```

Open **http://localhost:5173**. Use this exact browser origin: CORS allows only `http://localhost:5173`, and Vite refuses to silently choose another port. Backend health is at http://localhost:8000/health and API documentation is at http://localhost:8000/docs. Health checks confirm that the server runs; the first chat checks service setup.

Write a message and click **Send**. If a refund is proposed, the page shows its order and amount. Click **Approve refund** or **Reject refund**. The browser sends a decision, not an editable order or amount. Refunds still must pass all Python checks.

**New conversation** drops the browser's thread ID so the next message starts fresh memory. It does not approve an abandoned refund or erase earlier refund records. Keep a tab open to continue its conversation; refreshing the page starts a new browser conversation.

To change the backend address, copy `frontend/.env.example` to `frontend/.env`, change `VITE_API_URL`, and restart Vite. Never put private keys in a `VITE_` variable; Vite includes those variables in browser code.

## Turn on LangSmith

In the root `.env` file, set:

```dotenv
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=YOUR_PRIVATE_LANGSMITH_KEY
LANGSMITH_PROJECT=trailmix-session-12
```

Restart the backend after changing `.env`. Set `LANGSMITH_TRACING=false` to run without tracing. If tracing is requested but its key is missing, setup prints one warning and the agent continues without tracing. A LangSmith outage does not authorize a refund or change its checks.

Each initial message is named **trailmix-chat**. Each approval request is named **trailmix-resume** and contains a **human_approval** step. They share `thread_id` metadata on their parent and child runs, plus the tags `session-12` and `web` or `cli`.

These are separate traces grouped into one LangSmith **thread**. Keeping a parent trace open while a person waits would add lifecycle code and include human waiting time in its duration. Thread grouping is easier to follow and keeps each request's duration useful. See [LangSmith threads](https://docs.langchain.com/langsmith/threads).

A trace includes model calls, tool inputs and outputs, the drafting chain, a **handbook_retrieval** retriever step with actual returned chunks and heading citations, and its **handbook_query_embedding** model step. The approval decision records the exact order, amount, and approve/reject answer. Click **View trace in LangSmith** beside a reply when a trace URL is available. The root project and your LangSmith account determine who can open the private link; the app does not publish traces.

The CLI flushes queued traces before exit. The backend flushes on graceful shutdown. Traces contain chat and tool data; order lookup reads only the allowed support fields. API keys are never passed as trace inputs.

## The CLI still works

From the repository root with the environment activated:

```bash
python main.py "My stove smells of gas. Order T-1042. I want my money back."
python main.py --tickets
python main.py --help
```

CLI approvals use `approve / reject` in the terminal. Any answer other than `approve` rejects. The CLI and web app use the same agent, tool functions, refund ledger, and step budget.

## What each file does

| File | Purpose |
| --- | --- |
| `main.py` | Small terminal entry point for one complaint or six test tickets. |
| `backend/api.py` | Validate JSON, expose three endpoints, and restrict CORS. |
| `backend/config.py` | Load private settings, configure logging, and keep the original constants and prompts. |
| `backend/agent.py` | Run, pause, resume, remember conversations, and enforce each message's remaining step budget. |
| `backend/tools.py` | Look up orders, retrieve handbook chunks, draft replies, and record eligible refunds. |
| `backend/approvals.py` | Match one-use approval to the exact order and amount, isolated from other invocations. |
| `backend/tracing.py` | Set thread metadata, trace human decisions, get private trace URLs, and flush queued traces. |
| `backend/tickets.py` | Run and score the original six complaints. |
| `frontend/src/App.jsx` | Three React components: chat page, message, and refund card. |
| `frontend/src/api.js` | Send JSON requests to FastAPI and report readable errors. |
| `frontend/src/main.jsx` | Mount React in the HTML page. |
| `frontend/src/styles.css` | Plain CSS for the chat, controls, refund card, and small screens. |
| `frontend/vite.config.js`, `frontend/index.html` | Vite setup and HTML entry point. |
| `requirements.txt`, `frontend/package.json`, `frontend/package-lock.json` | Exact direct dependency pins and reproducible npm resolution. |
| `.env.example`, `frontend/.env.example`, `.gitignore` | Safe setting templates and private/generated file exclusions. |
| `tests/` | Scripted-model regression, API, and mocked tracing tests with network access blocked. |
| `docs/FORK_INSTRUCTIONS.md`, `docs/LAB.md` | Five-step fork guide and ten-minute lab. |
| `data/orders.csv`, `data/test_tickets.csv` | Fictional support fields and the six original test complaints. |

## How files connect

```mermaid
flowchart TD
    PAGE["frontend/src/App.jsx"] --> HTTP["frontend/src/api.js"]
    HTTP --> API["backend/api.py"]
    CLI["main.py"] --> AGENT["backend/agent.py"]
    CLI --> TICKETS["backend/tickets.py"]
    TICKETS --> AGENT
    API --> AGENT
    AGENT --> TOOLS["backend/tools.py"]
    AGENT --> APPROVALS["backend/approvals.py"]
    TOOLS --> APPROVALS
    AGENT --> TRACING["backend/tracing.py"]
    AGENT --> CONFIG["backend/config.py"]
    TOOLS --> CONFIG
```

The backend modules use shared configuration. `api.py` checks setup and the existing handbook before creating its shared agent.

## One request and a refund decision

```mermaid
sequenceDiagram
    participant Browser as React page
    participant API as FastAPI
    participant Agent as Gemini agent
    participant Tools as Python tools
    participant Smith as LangSmith
    Browser->>API: POST /chat with message and optional thread_id
    API->>Agent: Run with memory and remaining budget
    Agent->>Tools: Search handbook and look up order
    Tools-->>Agent: Cited chunks and verified facts
    Agent-->>API: Pause before issue_refund
    API-->>Browser: Exact pending refund and trace URL
    Browser->>API: POST /approve with decision and card ID
    API->>Smith: Trace exact human decision
    API->>Agent: Resume the same thread
    Agent->>Tools: issue_refund after approval
    Tools-->>Agent: Confirmation or guardrail refusal
    Agent-->>API: Reply
    API-->>Browser: Reply and resumed trace URL
    Note over API,Smith: Both requests and all child runs share thread_id metadata
```

## Memory approvals and step limits

The same thread ID keeps conversation history. Each new customer message gets a fresh `MAX_STEPS = 10` budget; its approval resumes share what remains. Old chat history does not consume the next message's budget. The Session 11 step counter and LangGraph recursion guard remain in use.

`InMemorySaver` and the session dictionary are for one local backend process. Restarting clears conversation memory; start a new browser conversation afterward. Production needs a durable checkpointer, shared session storage, and authentication. Run this teaching app locally, not as a public service.

Each invocation gets its own approval list. A permission matches exactly one order and amount and is consumed once. A per-conversation lock serializes requests. Batched refund requests are reviewed one card at a time, then resumed together with ordered decisions. The page returns the card's `approval_id` so stale or repeated button presses cannot decide another card. Direct API users may omit that field for a single pending action; batches require it.

The refund tool still checks that the order exists, is delivered, has not already been refunded, and that the amount is positive, finite, in whole cents, and no greater than its price. A lock prevents concurrent duplicate ledger writes. Records go to root `output/refunds.csv`, which is created on the first approved refund and ignored by Git. Restarting does not erase it.

## Run offline checks

```bash
python -m pytest -q
python -m pip check
cd frontend
npm run build
```

Tests disable `.env` loading, block network requests, use a scripted model with the real LangChain approval middleware, and write refunds only in temporary folders. The tracing test uses mocked SDK transport methods and inspects the actual run envelopes; it never uploads to LangSmith. A scripted prompt-injection test checks routing and writes, while live Gemini behavior still requires reviewing ticket 6.

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| Missing key | Set Google and Pinecone keys in the root `.env`, then restart the backend. LangSmith tracing is optional. |
| Empty handbook | Run Session 10's `python chatbot.py --ingest` in that repository. |
| CORS error | Open `http://localhost:5173`, use port 5173, and check `VITE_API_URL`. Restart Vite after editing its environment. |
| Backend unavailable | Start Uvicorn from the repository root and check `/health`. Verify port 8000 is free. |
| 429 / 500 from a service | Wait, inspect quota/service availability, and retry in a new conversation. |
| No traces appearing | Set tracing true, supply its private key, check the project name, restart, and allow uploads to finish. Look in Threads using the displayed ID. |
| No trace link | Check the backend's LangSmith warning and project access; tracing may be disabled or the service unavailable. |
| No model cost | Token usage and model pricing determine cost. Blank cost is unavailable, not zero; record that limitation in the lab. |
| Approval conflict | Review the latest card. A decided card cannot be used again; finish a pending review before sending another message. |
| Step limit reached | Inspect repeated tool calls and start a new conversation. |
| Already refunded | The ledger remembers previous refunds for the order. |
| Model unavailable | Report the provider error to the instructor. Do not silently substitute another model. |
