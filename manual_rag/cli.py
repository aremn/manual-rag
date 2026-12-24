import argparse
import json
import os
import sys
from functools import partial
from pathlib import Path

from openai import OpenAI

from . import codegen_agent, react_agent, structured_agent
from .answer import NoAnswerError
from .documents import DocumentStore
from .evaluation import evaluate, load_examples

STRATEGIES = {
    "react": react_agent.answer,
    "structured": structured_agent.answer,
    "codegen": codegen_agent.answer,
}


def main() -> None:
    parser = argparse.ArgumentParser(prog="manual-rag")
    commands = parser.add_subparsers(dest="command", required=True)

    search = commands.add_parser("search", help="Search documents without calling a model.")
    search.add_argument("query")

    ask = commands.add_parser("ask", help="Answer one question.")
    ask.add_argument("question")

    evaluation = commands.add_parser("eval", help="Score a strategy on labelled questions.")
    evaluation.add_argument("questions", type=Path, help="JSONL: question, expected_pages.")
    evaluation.add_argument("--out", type=Path, help="By default, a file in outputs/.")

    for command in (search, ask, evaluation):
        command.add_argument("--docs", type=Path, required=True)
    for command in (ask, evaluation):
        command.add_argument("--strategy", choices=STRATEGIES, default="react")
        command.add_argument("--model", default=os.environ.get("MANUAL_RAG_MODEL", "gpt-5.1"))

    args = parser.parse_args()
    store = DocumentStore(args.docs)

    if args.command == "search":
        for match in store.search(args.query):
            print(f"{match.path}, page {match.page}: {match.snippet}")
        return

    run = partial(STRATEGIES[args.strategy], store=store, client=OpenAI(), model=args.model)
    if args.command == "ask":
        try:
            result = run(args.question)
        except NoAnswerError as error:
            sys.exit(str(error))
        print(result.answer)
        for citation in result.citations:
            print(f"- {citation.path}, page {citation.page}: {citation.quote}")
    else:
        out = args.out or Path("outputs", f"{args.questions.stem}-{args.strategy}.jsonl")
        metrics = evaluate(load_examples(args.questions), run, out)
        print(json.dumps(metrics.summary(), indent=2))
