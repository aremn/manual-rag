import json
from types import SimpleNamespace

import httpx
import pytest
from openai import OpenAI
from pydantic import ValidationError

from manual_rag import codegen_agent, react_agent, structured_agent
from manual_rag.answer import NOT_FOUND, Answer, Citation, NoAnswerError
from manual_rag.documents import DocumentStore, UnreadableDocumentError
from manual_rag.program import ProgramError, run_program
from manual_rag.tools import ReadPages, Search, run_tool

ANSWER = {
    "answer": "Before departure.",
    "citations": [{"path": "manual.pdf", "page": 2, "quote": "checked before departure"}],
}


class FakeClient:
    """Replays scripted messages and records the conversation sent to the model."""

    def __init__(self, *messages):
        self.script = list(messages)
        self.requests = []
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self._reply, parse=self._reply)
        )

    def _reply(self, *, messages, **_):
        self.requests.append(list(messages))
        return SimpleNamespace(choices=[SimpleNamespace(message=self.script.pop(0))])


def tool_call(name, arguments):
    function = SimpleNamespace(name=name, arguments=json.dumps(arguments))
    return SimpleNamespace(tool_calls=[SimpleNamespace(id="call", function=function)])


def test_react_feeds_search_results_back_and_returns_citations(store):
    client = FakeClient(tool_call("search", {"query": "fuel"}), tool_call("submit_answer", ANSWER))
    result = react_agent.answer("When is fuel checked?", store, client=client, model="test")
    assert result.citations[0].page == 2
    observation = json.loads(client.requests[1][-1]["content"])
    assert [match["page"] for match in observation["matches"]] == [2, 3]


def test_react_cannot_read_outside_the_document_root(store):
    outside = str(store.root.parent / "private.txt")
    client = FakeClient(
        tool_call("read_pages", {"path": outside, "start": 1, "end": 1}),
        tool_call("submit_answer", ANSWER),
    )
    react_agent.answer("?", store, client=client, model="test")
    observation = client.requests[1][-1]["content"]
    assert "outside the document root" in observation
    assert "secret" not in observation


def test_react_recovers_from_invalid_calls_and_stops_at_the_limit(store):
    client = FakeClient(
        tool_call("submit_answer", {"answer": "no citations field"}),
        tool_call("read_pages", {"path": "manual.pdf"}),
        tool_call("unknown", {}),
    )
    with pytest.raises(NoAnswerError):
        react_agent.answer("?", store, client=client, model="test", max_steps=3)
    assert "Invalid answer" in client.requests[1][-1]["content"]
    assert "error" in client.requests[2][-1]["content"]


def test_structured_agent_executes_the_planned_action(store):
    def step(action):
        planned = structured_agent.NextStep(current_state="", remaining_steps=["x"], action=action)
        return SimpleNamespace(parsed=planned, refusal=None)

    client = FakeClient(step(Search(query="fuel")), step(Answer(**ANSWER)))
    result = structured_agent.answer("?", store, client=client, model="test")
    assert result.citations == [Citation(**ANSWER["citations"][0])]
    assert "manual.pdf" in client.requests[1][-1]["content"]


def test_structured_agent_can_correct_an_invalid_step(store):
    def reply(request):
        requests.append(json.loads(request.content))
        action = {"query": "x"} if len(requests) == 1 else ANSWER
        step = {"current_state": "", "remaining_steps": [], "action": action}
        message = {"role": "assistant", "content": json.dumps(step)}
        choice = {"index": 0, "message": message, "finish_reason": "stop"}
        body = {"id": "1", "object": "chat.completion", "created": 1, "model": "m"}
        return httpx.Response(200, json={**body, "choices": [choice]})

    requests = []
    http = httpx.Client(transport=httpx.MockTransport(reply))
    client = OpenAI(api_key="test", http_client=http)
    result = structured_agent.answer("?", store, client=client, model="test")
    assert result.citations[0].page == 2
    assert "Invalid step" in requests[1]["messages"][-1]["content"]


def test_codegen_retries_with_the_traceback(store):
    good = """```python
def solve(question):
    match = search("before departure")[0]
    citation = {"path": match.path, "page": match.page, "quote": match.snippet}
    return {"answer": "Before departure.", "citations": [citation]}
```"""
    client = FakeClient(
        SimpleNamespace(content="```python\ndef solve(question):\n    return missing\n```"),
        SimpleNamespace(content=good),
    )
    result = codegen_agent.answer("?", store, client=client, model="test")
    assert result.citations[0].page == 2
    assert "NameError" in client.requests[1][-1]["content"]


def test_an_unreadable_file_stops_generated_code_too(tmp_path):
    (tmp_path / "old.txt").write_bytes(b"-11\xb0C")
    with pytest.raises(UnreadableDocumentError, match="old.txt"):
        codegen_agent.answer("?", DocumentStore(tmp_path), client=FakeClient(), model="test")


def test_generated_code_does_not_see_the_api_key(store, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "secret")
    code = "import os\ndef solve(question):\n    print('noise')\n    return dict(os.environ)"
    assert "OPENAI_API_KEY" not in run_program(code, "?", store)


def test_generated_code_that_never_ends_is_stopped(store):
    with pytest.raises(ProgramError, match="stopped after 2 s"):
        run_program("while True: pass", "?", store, timeout_seconds=2)


def test_requests_the_store_cannot_serve_go_back_to_the_model(store):
    for tool in (Search(query="  "), ReadPages(path="manual.pdf\0", start=1, end=1)):
        assert "error" in json.loads(run_tool(tool, store))


def test_broken_search_is_not_read_as_a_request_to_list_documents():
    step = {"current_state": "", "remaining_steps": [], "action": {"query": "x"}}
    with pytest.raises(ValidationError):
        structured_agent.NextStep.model_validate(step)


WRONG_PAGE = {**ANSWER, "citations": [{**ANSWER["citations"][0], "page": 3}]}


def test_react_rejects_a_quote_that_drops_a_leading_digit(tmp_path):
    (tmp_path / "limits.txt").write_text("Minimum altitude: 1500 ft", encoding="utf-8")

    def submit(value):
        citation = {"path": "limits.txt", "page": 1, "quote": value}
        return tool_call("submit_answer", {"answer": value, "citations": [citation]})

    client = FakeClient(submit("500 ft"), submit("1500 ft"))
    result = react_agent.answer(
        "Minimum altitude?", DocumentStore(tmp_path), client=client, model="test"
    )
    assert result.answer == "1500 ft"
    assert "not on page 1" in client.requests[1][-1]["content"]


def test_react_answer_with_a_quote_from_another_page_is_sent_back(store):
    client = FakeClient(tool_call("submit_answer", WRONG_PAGE), tool_call("submit_answer", ANSWER))
    result = react_agent.answer("?", store, client=client, model="test")
    assert result.citations[0].page == 2
    assert "not on page 3" in client.requests[1][-1]["content"]


def test_structured_answer_with_a_quote_from_another_page_is_sent_back(store):
    def step(answer):
        planned = structured_agent.NextStep(
            current_state="", remaining_steps=["x"], action=Answer(**answer)
        )
        return SimpleNamespace(parsed=planned, refusal=None)

    client = FakeClient(step(WRONG_PAGE), step(ANSWER))
    result = structured_agent.answer("?", store, client=client, model="test")
    assert result.citations[0].page == 2
    assert "not on page 3" in client.requests[1][-1]["content"]


def test_search_says_how_many_pages_were_left_out(tmp_path):
    for number in range(25):
        (tmp_path / f"{number}.txt").write_text("fuel", encoding="utf-8")
    result = json.loads(run_tool(Search(query="fuel"), DocumentStore(tmp_path)))
    assert (result["pages_found"], len(result["matches"])) == (25, 20)


def test_answer_without_a_citation_is_sent_back(store):
    from_memory = {"answer": "Before every flight.", "citations": []}
    not_found = {"answer": NOT_FOUND, "citations": []}
    client = FakeClient(
        tool_call("submit_answer", from_memory), tool_call("submit_answer", not_found)
    )
    assert react_agent.answer("?", store, client=client, model="test").answer == NOT_FOUND
    assert "needs a citation" in client.requests[1][-1]["content"]


def test_not_found_with_a_citation_is_sent_back(store):
    citation = {"path": "manual.pdf", "page": 2, "quote": "checked before departure"}
    client = FakeClient(
        tool_call("submit_answer", {"answer": NOT_FOUND, "citations": [citation]}),
        tool_call("submit_answer", {"answer": NOT_FOUND, "citations": []}),
    )
    assert react_agent.answer("?", store, client=client, model="test").citations == []
    assert "remove them" in client.requests[1][-1]["content"]


@pytest.mark.parametrize("tag", ["", "python", "py", "Python3"])
def test_code_is_taken_out_of_its_block(tag):
    code = 'text.replace("```", "")'
    assert codegen_agent.extract_code(f"Here:\n```{tag}\n{code}\n```\nDone") == code
