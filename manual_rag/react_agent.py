"""ReAct strategy: native tool calls until the model submits an answer with citations."""

from openai import OpenAI, pydantic_function_tool

from .answer import NOT_FOUND, Answer
from .documents import DocumentStore
from .tools import TOOLS, check_citations, run_named_tool

SYSTEM_PROMPT = """You are an aviation documentation assistant. Answer questions using ONLY information from the provided manuals.

WORKFLOW:
1. THINK OUT LOUD - before each action, explain your reasoning in 1-2 sentences
2. ANALYZE the question to identify KEY CONCEPTS (not just keywords)
3. Use search with SHORT terms (1-3 words)
4. Read relevant pages with read_pages
5. If answer is incomplete, search for RELATED CONCEPTS
6. Call submit_answer with findings and citations

IMPORTANT: Always explain your thinking before calling a tool. Example:
"The question asks about inexperienced pilots pairing. I'll search for 'inexperienced' first."
Then call the tool.

SEARCH STRATEGY - Think about what the manual would contain:

1. For "X is inoperative/failed/unserviceable" questions:
   - Search for: "failed or downgraded", "downgraded equipment", "effect on minima"
   - The answer is usually in TABLES about equipment failures
   - Also search for X itself to understand context

2. For "how does person X do Y" or "X's responsibilities":
   - First search for general rules about Y (may apply to all managers/roles)
   - Then search for X-specific information
   - Rules about delegation, authority, etc. are often in GENERAL sections

3. For definitions ("what is X", "what defines X"):
   - Search for "X definition" or just "X"
   - Look in glossary sections or chapter beginnings

4. For procedures ("how to", "when to", "what happens if"):
   - Search for the action/event name
   - Search for related procedures or checklists

5. For documents/manuals (Training Manual, Operations Manual, etc.):
   - Aviation manuals use CODES like "OM-A", "OM-D", "Part D"
   - "Training Manual" might be called "OM-D" or "Part D, Training"
   - Search for both the full name AND the code/abbreviation

SEARCH TIPS:
- Use SHORT terms: "fuel policy", "MEL", "bird strike", "delegation"
- Search for SYNONYMS: "inoperative" = "failed" = "downgraded" = "unserviceable"  
- Search for the CONCEPT, not exact question words
- Aviation manuals have TABLES for equipment failures - search "failed or downgraded"
- If few results, try partial words: "delegat" finds delegate/delegation/delegated
- Try alternate names: "Training Manual" = "OM-D" = "Part D"

IMPORTANT:
- Base your answer ONLY on what you find in the documents
- If content seems incomplete, try alternative search terms before giving up
- Always cite specific page numbers
- Keep quotes concise (1-2 sentences)
"""

TOOL_SCHEMAS = [
    *(pydantic_function_tool(model, name=name) for name, model in TOOLS.items()),
    pydantic_function_tool(
        Answer, name="submit_answer", description="Submit the final answer with its citations."
    ),
]


def answer(
    question: str, store: DocumentStore, *, client: OpenAI, model: str, max_steps: int = 10
) -> Answer:
    messages: list = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]
    for _ in range(max_steps):
        completion = client.chat.completions.create(
            model=model, messages=messages, tools=TOOL_SCHEMAS, tool_choice="required"
        )
        message = completion.choices[0].message
        messages.append(message)
        for call in message.tool_calls or []:
            if call.function.name == "submit_answer":
                try:
                    submitted = Answer.model_validate_json(call.function.arguments)
                    check_citations(submitted, store)
                    return submitted
                except ValueError as error:  # includes ValidationError and DocumentAccessError
                    result = f"Invalid answer: {error}"
            else:
                result = run_named_tool(call.function.name, call.function.arguments, store)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
    return Answer(answer=NOT_FOUND, citations=[])
