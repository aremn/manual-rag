# Manual RAG

Answers questions about long technical manuals and cites the exact page for each claim.

Built for a 558-page aviation operations manual. The manual, the questions and the answers are confidential and are not included. Bring your own PDF, DOCX, PPTX, XLSX or text files.

## Result

Three retrieval strategies were benchmarked on 14 labelled questions and scored by cited page. ReAct won:

| Metric | Value | Pages |
| --- | --- | --- |
| Precision, repeated citations counted once | 86.4% | 19 of 22 |
| Recall | 67.9% | 19 of 28 |

It is a small set and the prompt was tuned on it, so read these as development numbers.

Anyone can repeat the comparison on a public manual, the 312-page FAA Instrument Procedures Handbook. The prompts were not changed for it. 20 questions it answers and 15 it does not, one run each with `gemini-3.5-flash`:

| Strategy | Precision | Recall | Questions with a correct page | Refused when the manual has no answer |
| --- | --- | --- | --- | --- |
| ReAct | 88.5% (23/26) | 88.5% (23/26) | 18 of 20 | 15 of 15 |
| Structured | 88.5% (23/26) | 88.5% (23/26) | 20 of 20 | 15 of 15 |
| Codegen | 27.5% (14/51) | 53.8% (14/26) | 13 of 20 | 15 of 15 |

Both were measured before search learned to find words split by a hyphen. [Evaluation](docs/evaluation.md) has the details and limits.

## How it works

```mermaid
flowchart LR
    Q[Question] --> S{Strategy}
    S --> R[ReAct: native tool calls]
    S --> T[Structured: one parsed step at a time]
    S --> C[Codegen: model writes solve]
    R & T & C --> D[DocumentStore: search, read pages]
    D --> A[Answer with path, page, quote]
    A --> E[Page precision and recall]
```

- **Search instead of embeddings.** The model searches for short terms, reads the pages and tries synonyms. Page numbers come from the file, so there are no chunks to map back.
- **Phrases survive line breaks.** In the FAA handbook, a plain text search for common two-word terms missed 8.5% of the pages, because the line ends inside the phrase. Words split by a hyphen, such as "naviga-tion" or "in-flight", are found too.
- **Quotes are checked.** An answer is accepted only if every quote is on the page it is cited from. Otherwise the model gets the error and corrects it.
- **No citation, no answer.** Without a quote the only accepted answer is "Not found in the provided manuals." Before this rule, codegen answered 5 of the 15 questions above from the model's own knowledge.
- **One access layer.** All strategies use `DocumentStore`. It rejects paths outside the document folder, because the paths come from a model. Generated code can bypass it, see Limits.
- **Errors go back to the model.** A bad path or page range is returned as a tool error the agent can correct, not replaced with a nearby page.

## Run

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run manual-rag search "fuel policy" --docs ./manuals
```

Search needs no API key. The commands below need `OPENAI_API_KEY`. For Gemini or another model with an OpenAI-compatible API, also set `OPENAI_BASE_URL` and `MANUAL_RAG_MODEL`:

```sh
uv run manual-rag ask "When must fuel be checked?" --docs ./manuals
uv run manual-rag eval questions.jsonl --docs ./manuals --strategy react
```

Each line of `questions.jsonl` looks like `{"question": "...", "expected_pages": [12, 13]}`. With several documents, add `"path": "manual.pdf"`, so a page of the wrong document does not count. An empty `expected_pages` marks a question the documents do not answer.

```sh
uv run pytest
```

Tests use generated documents and a scripted model, so they run offline.

## Limits

- Scanned PDFs need OCR first.
- Search is literal. A question whose wording never appears in the manual depends on the model guessing a synonym.
- The codegen strategy runs generated Python. It gets its own process with a time limit and without API keys, but that is not a sandbox: it still has your files and network. Use it only with trusted documents and questions.
- Page scoring does not check the wording of the answer. A checked quote is real, but it may still not support the claim.
