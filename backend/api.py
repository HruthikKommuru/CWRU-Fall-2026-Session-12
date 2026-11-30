"""FastAPI translates browser requests into the same agent functions used by the CLI."""
from contextlib import asynccontextmanager
from threading import Lock
from typing import Literal
from uuid import UUID, uuid4
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from .agent import approve, build_agent, chat
from .config import EMPTY_HANDBOOK, configure_logging, load_config
from .tools import get_store
from .tracing import flush_traces


# Pydantic checks incoming JSON before any model call can happen.
class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=10000, pattern=r"\S")
    thread_id: UUID | None = None


class ApprovalRequest(BaseModel):
    thread_id: UUID
    decision: Literal["approve", "reject"]
    approval_id: str | None = None


class ChatResponse(BaseModel):
    thread_id: str
    reply: str
    pending_refund: dict | None = None
    trace_url: str | None = None


# The lock also prevents simultaneous first requests from creating different memories.
_agent = None
_agent_lock = Lock()


def get_agent():
    """Create one shared agent so its checkpointer remembers browser conversations."""
    global _agent
    with _agent_lock:
        if _agent is not None:
            return _agent
        configure_logging()
        if not load_config():
            raise HTTPException(503, "Setup incomplete. Check the backend terminal for missing keys or files.")
        try:
            get_store()
            _agent = build_agent()
            return _agent
        except Exception as error:
            if isinstance(error, RuntimeError) and str(error) == EMPTY_HANDBOOK:
                raise HTTPException(503, EMPTY_HANDBOOK) from None
            raise HTTPException(503, "Service setup failed. Check keys/index; for 429/500, wait and retry.") from None


@asynccontextmanager
async def lifespan(app):
    """Flush queued traces when Uvicorn shuts down."""
    yield
    flush_traces()


app = FastAPI(title="TrailMix Session 12", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.get("/health")
def health():
    """Health checks need no keys and make no live service calls."""
    return {"status": "ok"}


@app.post("/chat", response_model=ChatResponse)
def send_message(body: ChatRequest, agent=Depends(get_agent)):
    """Keep an existing thread ID or create a new conversation."""
    if not body.message.strip():
        raise HTTPException(422, "Enter a message.")
    thread_id = str(body.thread_id or uuid4())
    try:
        return chat(agent, thread_id, body.message)
    except ValueError as error:
        raise HTTPException(409, str(error)) from None


@app.post("/approve", response_model=ChatResponse)
def decide_refund(body: ApprovalRequest, agent=Depends(get_agent)):
    """Use the pending server-side order/amount; the browser cannot edit them."""
    try:
        return approve(agent, str(body.thread_id), body.decision, body.approval_id)
    except KeyError:
        raise HTTPException(404, "Conversation not found. Start a new conversation.") from None
    except ValueError as error:
        raise HTTPException(409, str(error)) from None
