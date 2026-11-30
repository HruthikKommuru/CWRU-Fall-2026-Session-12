"""Offline test setup: never load private .env files or send tracing/model requests."""
import os
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"
os.environ.pop("LANGSMITH_API_KEY", None)

import socket
import requests
import pytest
from fastapi.testclient import TestClient
from langchain_core.documents import Document
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from backend import agent, api, tools


class ScriptedModel(BaseChatModel):
    """Return prepared tool calls through the real LangChain graph, without Gemini."""
    calls: list[list[dict]] = []
    turn: int = 0
    repeat: bool = False
    fail_after_first: bool = False

    @property
    def _llm_type(self):
        return "offline-scripted-model"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        if self.fail_after_first and self.turn:
            raise RuntimeError("offline-service-failure")
        calls = []
        if self.repeat:
            calls = [tool_call("issue_refund", {"order_id": "T-1042", "amount": 1}, str(self.turn))]
        elif self.turn < len(self.calls):
            calls = self.calls[self.turn]
        self.turn += 1
        message = AIMessage(content="" if calls else "Finished. [Policies > Returns]", tool_calls=calls)
        return ChatResult(generations=[ChatGeneration(message=message)])


def tool_call(name, args, call_id="call-1"):
    return {"name": name, "args": args, "id": call_id, "type": "tool_call"}


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    # A forgotten real client call must fail the test instead of reaching the internet.
    attempts = []
    def no_network(*args, **kwargs):
        attempts.append(True)
        raise AssertionError("Offline tests must not open a network connection")
    monkeypatch.setattr(requests.Session, "request", no_network)
    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
    monkeypatch.setattr(tools, "REFUNDS_PATH", tmp_path / "output/refunds.csv")
    agent._sessions.clear()
    monkeypatch.setattr(api, "_agent", None)
    yield
    api.app.dependency_overrides.clear()
    assert not attempts, "A test attempted an unmocked service call"


@pytest.fixture
def make_client(monkeypatch):
    def create(calls=None, repeat=False, fail=False):
        model = ScriptedModel(calls=calls or [], repeat=repeat, fail_after_first=fail)
        monkeypatch.setattr(agent, "init_chat_model", lambda name: model)
        graph = agent.build_agent()
        api.app.dependency_overrides[api.get_agent] = lambda: graph
        return TestClient(api.app), graph
    return create


@pytest.fixture
def handbook(monkeypatch):
    class Embeddings:
        def embed_query(self, query):
            return [0.1, 0.2]
    class Store:
        embeddings = Embeddings()
        def similarity_search_by_vector(self, vector, k, namespace):
            assert vector == [0.1, 0.2]
            assert k == 4 and namespace == "heading-800"
            return [Document(page_content="Check verified return conditions.", metadata={"section": "Policies", "topic": "Returns"})]
    monkeypatch.setattr(tools, "get_store", lambda: Store())
    monkeypatch.setattr(tools, "init_chat_model", lambda name: RunnableLambda(lambda prompt: "Verified draft. [Policies > Returns]"))
