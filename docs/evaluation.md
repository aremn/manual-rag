# Evaluation

January 2026. 14 questions about a 558-page manual, each labelled with the pages that contain the answer.

## Comparison

| Approach | Model | Precision | Recall | Questions with a correct page |
| --- | --- | --- | --- | --- |
| ReAct, final prompt | gpt-5.1 | 86.4% (19/22) | 67.9% (19/28) | 14 of 14 |
| ReAct, previous prompt | gpt-5.1 | 90.5% (19/21) | 67.9% (19/28) | 13 of 14 |
| Runtime code generation, best run | gpt-5.1 | 28.9% (13/45) | 46.4% (13/28) | 8 of 14 |
| Codex CLI with shell search, best prompt | gpt-5.2-codex | 31.2% | 19.2% (5/26) | 5 of 14 |

Three retrieval strategies were benchmarked on the same questions. ReAct had two scored prompts, code generation had four full runs, and the table shows the most balanced one. A run that cited nearly every page it opened reached 64.3% recall at 6.4% precision.

For ReAct and code generation, a page cited twice in one answer counts once. Counting every citation gives 65.5% precision (19/29) for both prompts. The Codex CLI precision was taken from its original report and may count repeats.

## Why ReAct

Generated programs either cited too many pages or stopped too early. The program is written before the model has read anything, while a ReAct agent can change its search after each page.

Codex CLI returned free text, so pages had to be parsed out of prose and were often missing. A typed `submit_answer` call removed that failure.

## Limits

- 14 questions is too few to separate close configurations.
- Prompts were tuned on the same questions. There is no held-out set.
- "Questions with a correct page" means at least one labelled page was cited. It is not answer accuracy.
- The numbers come from the original client build, which searched with `ugrep`. This version searches extracted page text in Python and has not been scored on that manual.
