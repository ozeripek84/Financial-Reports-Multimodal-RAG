# Financial-Reports-Multimodal-RAG

Annual reports hold their answers in tables, and a wrong but confident number is the most expensive mistake a
question-answering program can make. This one keeps tables whole, lets the language model only read, does the arithmetic
in Python, and shows the page and the row of every number; if one number is missing, the answer is "not found".

*Independent portfolio work with public documents; nothing here is a system or data of an employer, and it is not
investment advice.*

## Purpose

This project is for whoever wants to ask questions of documents full of numbers and has to decide how much caution the
program needs. It measures two safeguards against their simplest rivals on the same questions: keeping every table in one
piece, and letting the model only read while code checks and calculates. It also asks whether looking at the charts helps.

**Step by step:** [walkthrough.ipynb](walkthrough.ipynb) is a lesson. It shows the program at work on the accounts of an
invented bakery, counts every result below again from the saved answers, and looks at where the safeguards help and where
they leak. GitHub shows it with all its outputs; `uv run --group notebook jupyter lab walkthrough.ipynb` opens it on your
machine.

```mermaid
flowchart LR
    Q[Question] --> P["Plan<br/>model: which rows, which years, which formula"]
    PDF[Annual report, PDF] --> T["Parse<br/>every table stays whole"] --> D[("Qdrant<br/>words + meaning")]
    PDF -.-> F["Charts<br/>described by a seeing model<br/>(off by default)"] -.-> D
    P --> S[Search inside the report] --> R["Read<br/>model: copies the printed amounts"]
    D --> S
    R --> C{"Check<br/>code looks up the cell again"}
    C -- every number found --> K["Calculate<br/>Python"] --> A["Answer<br/>number, formula, page and row of each input"]
    C -- one is missing --> N[not found]
```

## Results

**The model is small, on purpose.** Everything was read by `qwen3.5:4b`, a small free model that runs on an ordinary computer. Size matters here: on separate questions `qwen3.5:2b` had 2 of 20 right and this one 10. I expect a stronger model to do better, but that was not measured, and it may help the simplest version as much as the one with safeguards.

50 published questions whose answer is one number, chosen before anything was measured, and
15 own questions that the report does not answer. Everything runs locally with
`qwen3.5:4b`, a small free model. **Keeping tables whole did not beat plain text here, and the safeguards did not
beat the simplest program.**

| 50 questions with an answer, 15 without | right | "not found" | **wrong but confident** | invented |
| --- | ---: | ---: | ---: | ---: |
| plain text (pypdf) | 34 (68%) | 8 (16%) | 8 (16%) | 4 |
| text that keeps the layout (pdfplumber) | 30 (60%) | 12 (24%) | 8 (16%) | 5 |
| tables found, then cut like text (pymupdf4llm) | 24 (48%) | 15 (30%) | 11 (22%) | 4 |
| **tables found and kept whole** (pymupdf4llm) | 33 (66%) | 8 (16%) | 9 (18%) | 4 |

Counting only the questions that one method got right and the other did not:

- whole tables against plain text: 4 against 5 questions, p = 1.00
- whole tables against the same tables cut like text: 11 against 2 questions, p = 0.02

So the only visible difference is that finding a table and then cutting it does harm, and with this many comparisons
that is a strong hint, not a proof.

| Same questions, same model | right | "not found" | **wrong but confident** | invented |
| --- | ---: | ---: | ---: | ---: |
| the model reads and calculates, plain text | 37 (74%) | 9 (18%) | 4 (8%) | 0 |
| the model reads and calculates, whole tables | 32 (64%) | 14 (28%) | 4 (8%) | 0 |
| the model reads, Python calculates, no check | 32 (64%) | 8 (16%) | 10 (20%) | 4 |
| **the model reads, code checks, Python calculates** | 33 (66%) | 8 (16%) | 9 (18%) | 4 |

The simplest program got the same passages, which were searched with the help of the plan; one step with a search by the
question alone was not measured.

The safeguards were the idea of this project, and with this model they did not pay (last row against the first:
6 against 10 questions, p = 0.45). Every number they show is really on the page they name
(99 of 99, checked by code; counted are the amounts shown
in the answers to the 50 questions that have one), but it can be the wrong number for the
question. Splitting the work also creates a mistake that a single step does not make: the plan turns "operating
income of Flipkart" into "operating income", the reader finds that number, and nothing notices that the subsidiary is
gone. Three of the invented answers came about like this; the model that sees the whole question at once invented none.
What the safeguards do give is a trail: each amount with its page and row, so a person can check an answer in a minute.

What went wrong, sorted by hand by an AI assistant into the first step that failed ([failures.json](evals/failures.json)):

| What went wrong | plain text (pypdf) | tables found and kept whole (pymupdf4llm) |
| --- | ---: | ---: |
| the plan was wrong: formula or items | 8 | 8 |
| the plan lost a detail of the question: a subsidiary became the whole company | 3 | 3 |
| the passage with the number was not found | 1 | 6 |
| wrong row or year, or the right one was not seen | 7 | 4 |
| a mistake in this program | 1 | 0 |

**Controls.** With the report of another company, or with passages picked at random, almost nothing may be answered:

| 50 questions | right | "not found" | **wrong but confident** |
| --- | ---: | ---: | ---: |
| report of another company, no check | 0 (0%) | 46 (92%) | 4 (8%) |
| report of another company | 0 (0%) | 50 (100%) | 0 (0%) |
| right report, passages picked at random | 2 (4%) | 45 (90%) | 3 (6%) |

**Search.** Asked by words, by meaning and by both together:

| All pages with the answer were found | by words | by meaning | by both |
| --- | ---: | ---: | ---: |
| plain text (pypdf) | 44% | 80% | 82% |
| text that keeps the layout (pdfplumber) | 42% | 80% | 74% |
| tables found, then cut like text (pymupdf4llm) | 46% | 60% | 62% |
| tables found and kept whole (pymupdf4llm) | 38% | 76% | 66% |

**Parsing**, on GitHub's machines:

| Parser | pages | time per page | cost per page |
| --- | ---: | ---: | ---: |
| pypdf | 7325 | 0.02 s | $0 |
| pdfplumber | 7325 | 0.09 s | $0 |
| pymupdf4llm | 7325 | 0.20 s | $0 |

## Charts

16 more questions ask for a number that a chart shows and that a search in the text of the report does not
find. An AI assistant wrote them from the pages, and they were committed before the measurement
([charts.jsonl](evals/charts.jsonl)). The same small model (Apache-2.0, 4.7 billion parameters) looks at every page with a picture and
describes it, and the descriptions are searched like any text. The left half of the table is the program with the
safeguards, the right half the simplest one, where the model answers directly:

| 16 questions about charts | right | "not found" | wrong | simplest program: right | "not found" | wrong |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| charts off, plain text | 2 | 13 | 1 | 2 | 13 | 1 |
| charts off, whole tables | 1 | 13 | 2 | 2 | 12 | 2 |
| **charts described by the model that sees** | 2 | 11 | 3 | 11 | 4 | 1 |
| the same, but with the picture of another page | 1 | 13 | 2 | 2 | 11 | 3 |

**With the simplest program, describing the charts turns "not found" into right answers** (9 against 0 questions, p = 0.004
against the same tables without charts). With the picture of another page in its place the gain is gone, so it does come
from the chart.

**With the safeguards it brings nothing.** They ask for the two amounts of a share and divide them, but a pie chart prints
only the share. For the four questions about Block the check of the company also refused, because they say "Square, now
Block".

- **Seeing:** the expected number stood in 13 of 16 descriptions. In one of them it has the wrong
  name: 25 projects were described as Phase 1 instead of Phase 2, which led to a wrong answer.
- **Three questions were easier than intended:** the share can also be calculated from a table. That is where the right
  answers without charts come from. In the third (chart07) the calculation gives 19.3%, the chart prints 19%, and the
  grading counts that as wrong.
- **Time:** 86 seconds for a page with a picture on a machine without a graphics card, 50 pages
  in 8 reports, once per report.
- One change was made on separate questions before the test: the best description always goes to the model, because a few
  descriptions lose against hundreds of passages that use the same words.

## Run it

Needs [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com/download), no key and no Docker.

```bash
git clone https://github.com/ozeripek84/Financial-Reports-Multimodal-RAG.git && cd Financial-Reports-Multimodal-RAG
ollama pull qwen3.5:4b && ollama create qwen3.5:4b-16k -f Modelfile
uv run finreport ask "What was the working capital ratio of Corning at the end of fiscal 2022?"
```

The second command gives the model room for 16,384 tokens; Ollama's default of 4,096 is too small for the tables of one
question. The first question about a report downloads and parses it, which takes a few minutes. `uv run finreport
reports` lists the reports that can be asked.

Measure everything again:

```bash
uv run python evals/run.py all && uv run python evals/render_readme.py
```

On one computer this takes more than a day, because a model without a graphics card needs minutes per question. The
numbers here come from GitHub's free machines, where the parts run side by side
([measure.yml](.github/workflows/measure.yml), about four hours).

## Bring your own model

By default everything runs on your computer with `qwen3.5:4b` through Ollama. Copy `.env.example` to `.env` to use
another model; `.env` is not part of the repository. A different model in Ollama needs the same room: change its name
in [Modelfile](Modelfile) and create it like the one above.

```bash
# OpenAI, or any service or server with the same interface
LLM_PROVIDER=openai
LLM_MODEL=name-of-the-model
OPENAI_BASE_URL=https://address-of-the-service/v1   # leave out for OpenAI itself
OPENAI_API_KEY=...

# Anthropic
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=...
```

Every number on this page was measured with `qwen3.5:4b`. The other two paths are tested against stand-in servers
only, so how much better a stronger model does is **not measured**. This measures yours, on the same questions:

```bash
uv run python evals/run.py plan && uv run python evals/run.py whole
```

## Decisions, and what did not work

- **The model plans and reads, Python does the rest.** The model never sees a number while it plans, and never
  calculates. Python looks each amount up again in the row the model named, takes the column of the year that was asked
  for, takes the unit ("in millions") from the passage, and only then calculates.
- **A table goes to the model as it is, not as a summary.** The search sees something else: the title and the row names
  without the amounts, because a list of numbers says nothing about the topic of a table.
- **Every report is its own collection in Qdrant.** In a shared collection the weight of a word depends on which other
  reports are there, and the same question could get different passages on different days.
- **One entry per item.** At first the model could return a free list. It wrote "id a" instead of "a", repeated items, or
  went on for 20 minutes. Now the form has exactly one field for each item.
- **Three local models were tried on 22 separate questions** ([dev.jsonl](evals/dev.jsonl), reports that are not in the
  test): `qwen3.5:4b` had 10 of 20 right, `granite4.1:3b` 7 in a third of the time, `qwen3.5:2b` 2
  ([model_choice.json](evals/results/model_choice.json)).
- **Docling was left out**: reading a PDF with it needs PyTorch, which is too large for this project.
- **What I would change next** is the split between planning and reading: give the reader the whole question again, not
  only the name of the row. It is not done here, because the idea comes from the test questions and would need new ones.
- **Two known faults are left in**, because the test found them and repairing them would make the numbers above look
  better than they were: a plan that says "2021 total assets" is cut to "tal assets", and a formula written as `**a / b**`
  is not calculated. Each costs one question.

## Limits

- Only 50 of the 150 published questions are measured: all those whose answer is one number
  from the financial statements. Questions that need an opinion or an explanation are not, and neither are quarterly
  reports or press releases.
- The report is given. Finding the right report among many is not measured.
- Scanned reports are not measured.
- Charts are measured with 16 questions and one run, almost all about shares in pie and bar charts, and they
  are off by default (`FIGURES=1` turns them on). Only charts that are embedded as pictures are looked at; one drawn with
  lines is found by its printed text only.
- The program asks with the safeguards. The simplest one, which is the better one for charts, exists for the comparison
  ([charts.py](evals/charts.py)).
- "Right" means within 1%, or within the rounding the question asks for. A neighbouring row can be that close.
- In plain text there are no rows and columns, so the check can only confirm that the amount is printed there.
- The 15 questions without an answer and the 22 questions for trying things were written by
  the author of the program, with the help of an AI assistant. No finance expert has checked them.
- One run per question at temperature 0, one small model, 50 questions: a difference of a few
  questions between two rows is luck.
- The search numbers count a question only if every page the authors of the question named was found. The same amount is
  often printed on another page too, so an answer can be right without them.

## Data and licences

The questions are from [FinanceBench](https://github.com/patronus-ai/financebench) (Islam et al., 2023,
[arXiv:2311.11944](https://arxiv.org/abs/2311.11944)), licensed
[CC BY-NC 4.0](https://huggingface.co/datasets/PatronusAI/financebench): **not for commercial use**. Questions and reports
are downloaded from FinanceBench on GitHub at a fixed commit and are not part of this repository; only the ids of the
chosen questions are, and in the result files the expected amounts.

The code is under the MIT licence. It uses PyMuPDF4LLM, which is AGPL-3.0 or commercial: whoever offers this program as
a closed service needs that licence or another parser. Also used: Qdrant (local mode) and FastEmbed (Apache-2.0),
pdfplumber (MIT), pypdf (BSD), `bge-small-en-v1.5` (MIT).
