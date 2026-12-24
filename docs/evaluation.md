# Evaluation

## Confidential manual

January 2026. 14 questions about a 558-page manual, each labelled with the pages that contain the answer.

### Comparison

| Approach | Model | Precision | Recall | Questions with a correct page |
| --- | --- | --- | --- | --- |
| ReAct, final prompt | gpt-5.1 | 86.4% (19/22) | 67.9% (19/28) | 14 of 14 |
| ReAct, previous prompt | gpt-5.1 | 90.5% (19/21) | 67.9% (19/28) | 13 of 14 |
| Runtime code generation, best run | gpt-5.1 | 28.9% (13/45) | 46.4% (13/28) | 8 of 14 |
| Codex CLI with shell search, best prompt | gpt-5.2-codex | 31.2% | 19.2% (5/26) | 5 of 14 |

Three retrieval strategies were benchmarked on the same questions. ReAct had two scored prompts, code generation had four full runs, and the table shows the most balanced one. A run that cited nearly every page it opened reached 64.3% recall at 6.4% precision.

For ReAct and code generation, a page cited twice in one answer counts once. Counting every citation gives 65.5% precision (19/29) for both prompts. The Codex CLI precision was taken from its original report and may count repeats.

### Why ReAct

Generated programs either cited too many pages or stopped too early. The program is written before the model has read anything, while a ReAct agent can change its search after each page.

Codex CLI returned free text, so pages had to be parsed out of prose and were often missing. A typed `submit_answer` call removed that failure.

### Limits

- 14 questions is too few to separate close configurations.
- Prompts were tuned on the same questions. There is no held-out set.
- "Questions with a correct page" means at least one labelled page was cited. It is not answer accuracy.
- The numbers come from the original client build, which searched with `ugrep`. This version searches extracted page text in Python and has not been scored on that manual.

## Public manual

24 December 2026, this version of the code. The manual is the FAA Instrument Procedures Handbook, FAA-H-8083-16B, 312 pages. [`evals/handbook.jsonl`](../evals/handbook.jsonl) has 20 questions with an answer, [`evals/handbook-missing.jsonl`](../evals/handbook-missing.jsonl) has 15 without one, and [`evals/results`](../evals/results) has every reply.

| Strategy | Precision | Recall | Questions with a correct page | Refused when the manual has no answer |
| --- | --- | --- | --- | --- |
| ReAct | 88.5% (23/26) | 88.5% (23/26) | 18 of 20 | 15 of 15 |
| Structured | 88.5% (23/26) | 88.5% (23/26) | 20 of 20 | 15 of 15 |
| Codegen | 27.5% (14/51) | 53.8% (14/26) | 13 of 20 | 15 of 15 |

The 20 questions come from randomly drawn pages, reworded so that they rarely repeat the text. ReAct and Structured are too close to rank on 20 questions. Codegen is clearly behind, as it was on the confidential manual.

To repeat it, save the [handbook](https://www.faa.gov/sites/faa.gov/files/regulations_policies/handbooks_manuals/aviation/instrument_procedures_handbook/FAA-H-8083-16B.pdf) into a folder and run:

```sh
export OPENAI_API_KEY=...  # a Gemini key
export OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
uv run manual-rag eval evals/handbook.jsonl --docs ./handbook --model gemini-3.5-flash
uv run manual-rag eval evals/handbook-missing.jsonl --docs ./handbook --model gemini-3.5-flash
```

### Questions without an answer

The 15 questions are common pilot knowledge that a model can answer from memory, such as the color of 100LL fuel or the symptoms of hypoxia. I searched the handbook for the key terms of each one and found no answer.

| Strategy | Refused before | Refused now |
| --- | --- | --- |
| ReAct | 15 of 15 | 15 of 15 |
| Structured | 15 of 15 | 15 of 15 |
| Codegen | 10 of 15 | 15 of 15 |

Before, an answer without citations was accepted. Codegen used this for three answers from memory, and it gave two more with a quote that had nothing to do with the question. Now an answer needs a citation, or it must be exactly "Not found in the provided manuals.", and the prompts say so. The "before" column was read by hand, because refusals had no fixed wording then. Two of the ten codegen refusals were empty answers. One Structured refusal also cited a page. Such an answer is now sent back too, which was added after this run. So was another rule: a strategy that uses up its steps now ends with an error. In this table it still counted as a refusal, and the replies do not show how often that happened.

### Limits


- **Labels were corrected once.** The answers of the first run showed three pages that contain the answer and that I had missed: 18, 29 and 111. They have not changed since.
- **One run per strategy.** An earlier run with slightly different prompts gave ReAct 85.7% precision and 92.3% recall, Structured 87.5% and 80.8%, Codegen 33.3% and 38.5%. Differences of this size mean nothing here.
- **A refusal can be wrong.** ReAct did not find the answer to two questions that have one.
- **Finding phrases across line breaks did not change the score.** In the first run ReAct found the same 24 pages with the old search. It searches several times, so one missed page rarely matters.

The line break figure in the README comes from 722 two-word terms that occur on 5 to 60 pages of the handbook. A plain text search missed 592 of 6,940 page matches, and 364 terms lost at least one page.
