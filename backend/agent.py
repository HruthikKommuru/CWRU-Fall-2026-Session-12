"""Shared agent logic: run a message, pause for a refund, and resume after review."""
import logging
from threading import Lock
from uuid import uuid4
from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphRecursionError
from langgraph.types import Command
from langsmith import traceable

from .approvals import clear_approvals, grant_approvals, make_decision, review_actions
from .config import CHAT_MODEL, MAX_STEPS, SYSTEM_PROMPT
from .tools import TOOLS
from .tracing import conversation_trace, current_trace_url, record_approval

# Teaching app only: one process owns these conversations and their locks.
_sessions = {}


def build_agent():
    """Create the same Gemini agent and refund approval rule as Session 11."""
    return create_agent(
        model=init_chat_model(CHAT_MODEL),
        tools=TOOLS,
        system_prompt=SYSTEM_PROMPT,
        middleware=[HumanInTheLoopMiddleware(interrupt_on={"issue_refund": True})],
        # Production needs a durable checkpointer and shared conversation storage.
        checkpointer=InMemorySaver(),
    )


def count_steps(messages: list) -> int:
    """Count model turns and consecutive tool-result groups, as in Session 11."""
    steps = 0
    previous_was_tool = False
    for message in messages:
        is_tool = isinstance(message, ToolMessage)
        if isinstance(message, AIMessage):
            steps += 1
        elif is_tool and not previous_was_tool:
            steps += 1
        previous_was_tool = is_tool
    return steps


def log_message(message) -> None:
    """Show observable tool choices and results in the terminal."""
    if isinstance(message, AIMessage):
        for call in message.tool_calls:
            logging.info("REASON | model selected %s", call["name"])
            logging.info("ACT (proposed) | %s %s", call["name"], call["args"])
    elif isinstance(message, ToolMessage):
        logging.info("OBSERVE | %s", str(message.content)[:150])


def message_text(message) -> str:
    """Read plain text or Gemini text blocks without changing handbook citations."""
    if isinstance(message.content, str):
        return message.content
    parts = []
    for block in message.content:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(block["text"])
    return "\n".join(parts)


def session_for(thread_id: str, create: bool = False) -> dict:
    """Find a conversation; create it only for a new chat request."""
    if create:
        _sessions.setdefault(thread_id, {
            "lock": Lock(), "pending": [], "decisions": [], "approval_ids": [],
            "start": 0, "steps": 0, "failed": False,
        })
    if thread_id not in _sessions:
        raise KeyError("Conversation not found. Start a new conversation.")
    return _sessions[thread_id]


def response_for(thread_id: str, state: dict, reply: str, stopped: bool = False) -> dict:
    """Return the chat reply and the next exact refund awaiting a decision."""
    session = session_for(thread_id)
    pending_refund = None
    position = len(session["decisions"])
    if position < len(session["pending"]):
        action = session["pending"][position]
        pending_refund = {
            "order_id": action["args"]["order_id"],
            "amount": action["args"]["amount"],
            "approval_id": session["approval_ids"][position],
        }
    return {
        "thread_id": thread_id, "reply": reply, "pending_refund": pending_refund,
        "trace_url": current_trace_url(), "messages": state.get("messages", []),
        "steps": session["steps"], "stopped": stopped,
    }


def invoke_agent(agent, thread_id: str, request) -> dict:
    """Run until completion or a refund pause, preserving the current message's budget."""
    session = session_for(thread_id)
    settings = {
        "configurable": {"thread_id": thread_id},
        "metadata": {"thread_id": thread_id},
        "recursion_limit": max(1, MAX_STEPS - session["steps"]),
    }
    old_count = len(agent.get_state(settings).values.get("messages", []))
    stopped = False
    error_reply = None
    try:
        state = agent.invoke(request, config=settings)
        messages = state["messages"][session["start"]:]
        session["steps"] = count_steps(messages)
        pauses = state.get("__interrupt__", [])
        session["pending"] = []
        session["decisions"] = []
        session["approval_ids"] = []
        if pauses:
            if MAX_STEPS - session["steps"] < 2:
                raise GraphRecursionError("No steps left for another action.")
            session["pending"] = pauses[0].value["action_requests"]
            session["approval_ids"] = [str(uuid4()) for action in session["pending"]]
    except GraphRecursionError:
        error_reply = "Agent stopped: step limit reached. Start a new conversation."
        stopped = True
    except Exception:
        error_reply = "Agent request failed. Check keys; for 429/500, wait and retry in a new conversation."
        stopped = True
    finally:
        # Permissions exist only during this invocation, including worker tool calls.
        clear_approvals()

    if stopped:
        state = agent.get_state(settings).values
        session["steps"] = count_steps(state.get("messages", [])[session["start"]:])
        session["pending"] = []
        session["failed"] = True
        logging.warning("%s", error_reply)
    for message in state.get("messages", [])[old_count:]:
        log_message(message)
    reply = "Please review the proposed refund."
    if not session["pending"]:
        reply = "No answer."
        if state.get("messages"):
            reply = message_text(state["messages"][-1]) or "No answer."
    if error_reply:
        reply = error_reply
    logging.info("DONE | %s | %d steps", reply, session["steps"])
    return response_for(thread_id, state, reply, stopped)


# Exclude the Python agent object from trace inputs. Only chat data goes to LangSmith.
@traceable(name="trailmix-chat", process_inputs=lambda data: {"thread_id": data["thread_id"], "message": data["message"]})
def chat_run(agent, thread_id: str, message: str) -> dict:
    """Start a new message while keeping earlier messages in conversation memory."""
    session = session_for(thread_id)
    if session["pending"]:
        raise ValueError("Approve or reject the pending refund before sending another message.")
    if session["failed"]:
        raise ValueError("This run stopped. Start a new conversation.")
    previous = agent.get_state({"configurable": {"thread_id": thread_id}}).values
    session["start"] = len(previous.get("messages", []))
    session["steps"] = 0
    clear_approvals()
    return invoke_agent(agent, thread_id, {"messages": [{"role": "user", "content": message}]})


@traceable(name="trailmix-resume", process_inputs=lambda data: {"thread_id": data["thread_id"], "decision": data["decision"]})
def approval_run(agent, thread_id: str, decision: str, approval_id=None) -> dict:
    """Record the human decision, then resume once all pending actions are reviewed."""
    session = session_for(thread_id)
    position = len(session["decisions"])
    if position >= len(session["pending"]):
        raise ValueError("No refund is awaiting approval in this conversation.")
    # A card ID prevents a stale button from approving the next refund in a batch.
    expected_id = session["approval_ids"][position]
    if approval_id != expected_id and (approval_id is not None or len(session["pending"]) > 1):
        raise ValueError("This approval card is stale. Review the current refund.")
    action = session["pending"][position]
    record_approval(action["args"]["order_id"], action["args"]["amount"], decision)
    logging.info("APPROVAL | %s", decision)
    session["decisions"].append(make_decision(action, decision))
    if len(session["decisions"]) < len(session["pending"]):
        state = agent.get_state({"configurable": {"thread_id": thread_id}}).values
        return response_for(thread_id, state, "Please review the next proposed refund.")
    grant_approvals(session["pending"], session["decisions"])
    return invoke_agent(agent, thread_id, Command(resume={"decisions": session["decisions"]}))


def chat(agent, thread_id: str, message: str, channel: str = "web") -> dict:
    """Serialize requests for one conversation and attach its tracing metadata."""
    session = session_for(thread_id, create=True)
    with session["lock"], conversation_trace(thread_id, channel):
        return chat_run(agent, thread_id, message)


def approve(agent, thread_id: str, decision: str, approval_id=None, channel: str = "web") -> dict:
    """Resume only the conversation whose exact pending refund was reviewed."""
    if decision not in ("approve", "reject"):
        raise ValueError("Choose approve or reject.")
    session = session_for(thread_id)
    with session["lock"], conversation_trace(thread_id, channel):
        return approval_run(agent, thread_id, decision, approval_id)


def run_agent(agent, message: str) -> dict:
    """Keep the Session 11 CLI: ask for approval in the terminal and print its trace."""
    thread_id = str(uuid4())
    result = chat(agent, thread_id, message, channel="cli")
    try:
        while result["pending_refund"]:
            refund = result["pending_refund"]
            action = {"name": "issue_refund", "args": {"order_id": refund["order_id"], "amount": refund["amount"]}}
            decisions = review_actions([action])
            answer = decisions["decisions"][0]["type"]
            result = approve(agent, thread_id, answer, refund["approval_id"], channel="cli")
    except (EOFError, KeyboardInterrupt):
        clear_approvals()
        result["stopped"] = True
        logging.warning("Agent stopped: approval cancelled.")
    for message in result["messages"]:
        message.pretty_print()
    return result
