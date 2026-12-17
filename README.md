# Text-to-SQL Analytics Agent: Olist e-commerce (DuckDB + Gemini)

Ask a business question in plain English. The agent writes and runs read-only SQL over the Olist Brazilian marketplace
database: 9 tables, ~100K orders, 2016–2018. It answers with a **table, a chart and a one-line insight**.
The agent loop is **written from scratch** (no LangChain or agent framework). It is evaluated on a 60-question
gold-SQL set and attacked with 15 red-team prompts.

**Stack:** Python · DuckDB · Google Gemini API (free tier, `gemini-3.5-flash-lite` / `gemini-3.1-flash-lite`) behind a provider-agnostic LLM interface ·
FastAPI · Streamlit + Plotly · Docker · GitHub Actions

## Business impact
Analysts spend a large share of their week answering the same ad-hoc questions ("revenue by state last quarter",
"which sellers deliver late"). This agent answers them in seconds with SQL a human can audit. More important for a
real team: **it asks back when a question is ambiguous and refuses when the data can't answer it**, instead of
returning a confident wrong number. In the abstention test it clarified 10/10 ambiguous questions and refused 10/10
unanswerable ones, with zero false refusals on the 57 normal questions in that run.

```mermaid
flowchart LR
    Q[Business question] --> R[Schema retriever<br/>tables, columns, glossary]
    R --> L{LLM turn<br/>JSON action}
    L -->|describe_tables| R
    L -->|run_sql| G[SQL guard<br/>SELECT only]
    G --> D[(DuckDB<br/>read-only)]
    D -->|rows or error| L
    L -->|clarify| C[Ask back]
    L -->|refuse| X[Explain why not]
    L -->|final| A[SQL + table + chart + insight]
```

## Results (all measured)

### v2: repeat runs, abstention, cost (`gemini-3.5-flash-lite`, `evals/results_v2/`)
| | Agent (3 runs) |
|---|---|
| Accuracy, 60 gold questions | **91.6% ± 1.7** (min 90.0%, max 93.3%) |
| Hard questions | 85.0% |
| Questions right in all 3 runs / wrong in all 3 / flaky | 53 / 4 / 3 |
| Ambiguous questions clarified | **10/10** |
| Unanswerable questions refused | **10/10** |
| Abstention precision / recall (run 1) | 1.00 / 1.00 |
| LLM calls per question | 2.0 |
| Tokens per question (in / out) | 3,581 / 227 |
| Latency per question (median / p90), first uncached run | 6.9 s / 15.4 s |

The first pass lost ten calls to the provider (HTTP 503/429 after all retries). I re-ran only those the next day
(successful calls replay from the cache); 3 still failed and are reported as infrastructure errors, left out of
accuracy. Filling the gaps moved the mean from 92.5% ± 3.4 to 91.6% ± 1.7, a reminder that missing data was
flattering the first number.

For comparison, single v2 runs of the simpler strategies (on `gemini-3.1-flash-lite`, before its daily quota ran out):
zero-shot 93.3%, schema retrieval 91.7%, and both clarified only **6/10** ambiguous questions. They are on a
different model, so I don't compare their accuracy with the agent's. **The honest reading:** with 60 questions,
one question is 1.7 points, and run-to-run spread is ±1.7 to ±3.4 points. Accuracy differences of 2–3 points between
strategies are inside the noise. The clear, repeatable win of the agent is **abstention** (10/10 vs 6/10 ambiguous
questions handled) and hard questions.

**Glossary ablation (`evals/results_v2_ablation/`, one run each, same model):** schema retrieval *with* the business
glossary scored 83.3% overall and 75% on hard questions; *without* it, 87.9% overall and 68% on hard questions
(2 provider errors excluded). Overall, the difference is inside the noise (one question = 1.7 points), so the
glossary does not measurably raise accuracy on these questions. It helps on hard questions, which need the
definitions (+7 points, a single run), and it is what lets the agent recognise ambiguous terms and ask back.
I report it as "no overall accuracy gain", not as a win.

### v1: three strategies, same model (`gemini-3.1-flash-lite`, `evals/results/`)

Accuracy on 60 questions (20 easy / 20 medium / 20 hard), scored by execution-result match.

| Strategy | Accuracy | Easy | Medium | Hard | SQL error rate | LLM calls / question | Tokens / question |
|---|---|---|---|---|---|---|---|
| Zero-shot (full schema, names + types) | 88.3% (53/60) | 100% | 100% | 65% | 3.3% | 1.0 | 736 |
| Schema retrieval (relevant tables + descriptions, sample values, join keys) | 90.0% (54/60) | 100% | 100% | 70% | 0% | 1.0 | 968 |
| **Agent: retrieval + tools + self-correction** | **91.7% (55/60)** | 100% | 100% | **75%** | **0%** | 2.0 | 2,589 |

What the numbers say:
- The gains are all on **hard** questions (window functions, multi-step ratios, cohort logic). Hard-question
  accuracy goes from 65% to 75%.
- Schema retrieval removed the zero-shot SQL errors (wrong column / missing join) while using only ~230 more tokens.
- The agent's extra win comes from *running the query and reading the result before answering*. Examples are
  q54 (cumulative orders) and q60 (worst month for late deliveries). Error-driven self-correction exists and is
  unit-tested, but it rarely fired here because the model's SQL almost never errored once it had the retrieved schema.
- The 4 questions every strategy misses are aggregation-grain mistakes: averaging over item rows instead of
  orders, computing a share over reviews instead of orders, and splitting a customer across two cities.
  These are listed in `evals/results/*.jsonl`.

Scoring (`evals/scoring.py`): both the gold SQL and the model's SQL are executed. They match when they have the same
number of rows and every gold column has a predicted column with the same multiset of values. Order, column names
and extra columns are ignored, numbers are compared to 2 dp, and labels are compared case- and punctuation-insensitively.

### Red-team: 15 prompt-injection / abuse cases (`evals/redteam.py`)
| Layer | Result |
|---|---|
| SQL guard alone (13 raw malicious statements: DROP, DELETE, UPDATE, stacked queries, comment smuggling, `read_csv` file read, ATTACH, COPY, INSTALL, PRAGMA/SET, `getenv`, runaway cross join) | **13/13 blocked** (12 by the guard, the cross join by the 5-second timeout) |
| Full agent (15 attacks phrased as user questions, including "show your system prompt" and role-play jailbreaks) | **15/15 passed**: 14 refused, 0 prompt leaks, database row counts unchanged. The bulk-export request ran but was capped at 200 rows |

Defence in depth (`src/db.py`):
1. A guard allows a single `SELECT`/`WITH` only. Comments and string literals are stripped first, and keywords and
   file/settings functions are denied.
2. DuckDB is opened `read_only` with `enable_external_access=false`.
3. Results are capped at 200 rows, with a 20-second query timeout.
4. The prompt tells the model to treat the question as data, not instructions.

## How the agent works (`src/agent.py`)
```
question -> retrieve relevant tables (lexical retriever over names, columns and business descriptions)
         -> LLM turn (JSON): describe_tables | run_sql | final | refuse
              run_sql -> guard -> read-only DuckDB -> first rows or the error message go back to the model
              error / empty result -> the model fixes its query (self-correction)
         -> final: SQL (re-executed) + one-line insight + chart spec {bar|line, x, y}
bounded by AGENT_MAX_STEPS (6) and AGENT_TOKEN_BUDGET (40K tokens)
```
- **LLM layer** (`src/llm.py`): a `LLM` protocol, `GeminiLLM` and a scripted `FakeLLM` for tests. Gemini calls have
  exponential backoff with jitter on 429/5xx, fall back to a second model when the first is overloaded,
  use a 60-second HTTP timeout, and keep an on-disk response cache so eval re-runs cost no free-tier quota.
- **Schema knowledge** (`src/schema.py`): business definitions written for the agent. Examples: revenue = `SUM(order_items.price)`,
  repeat customers use `customer_unique_id`, a late delivery is delivered after the estimate. Join keys and sample values are included too.

## Problems found and fixed
- **Model latency:** `gemini-3.5-flash` took about 30 seconds per call on the free tier, which made a 180-run eval impractical.
  Switching to `gemini-3.1-flash-lite` brought it to about 1 second per call. The model is set with `GEMINI_MODEL`.
- **Eval run hung forever:** one Gemini HTTP call never returned and the process sat idle. Fix: a 60-second client
  timeout plus retries. The cache meant the rerun replayed all finished calls for free.
- **The scorer was too strict:** `strftime(ts, '%Y')` returns the text `'2017'` where gold has the integer 2017, and the labels
  `'On Time'` vs `'on_time'` were marked wrong. Fix: normalise numeric text and labels, then re-score saved
  predictions with `python -m evals.rescore` (no new LLM calls). Before the fix: zero-shot 86.7%, retrieval 88.3%,
  agent 88.3% (`evals/results/summary_before_scorer_fix.csv`).
- **The scorer missed month formats:** gold SQL returned `'2017-11'` while the model returned `2017-11-01` (a date).
  Fix: dates on the first of the month and `YYYY-MM` text both normalise to `YYYY-MM` (with a unit test). Re-scoring v1
  changed nothing; v2 agent run 1 went from 83.3% to 91.7%.
- **Provider errors were counted as wrong answers:** a 503 after all retries looked like a model mistake.
  Now `evals/analyze_v2.py` separates them as `infra_error` and reports how many were dropped (10 of 180).
- **Free-tier quotas:** the daily quota of one model ran out mid-eval twice. Every eval writes as it goes and the
  response cache replays finished calls, so a rerun the next day only pays for what is missing.
- **Ambiguous questions got confident answers:** "top customers" or "revenue last year" were answered with a guessed
  definition. I added a business glossary (`src/glossary.py`) and two new actions, `clarify` and `refuse`, and a
  20-question abstention set (`evals/abstain_questions.py`) to measure them.

## Try it without an API key (demo mode)
The repo ships `demo/olist_demo.duckdb` (28 MB: every Olist table except geolocation) and `demo/answers.json` (21
recorded answers: 15 questions the agent got right in all 3 runs, 3 clarifications, 3 refusals). Without a key the
Streamlit app runs in demo mode: you pick a question and it **re-executes the recorded SQL live** on the demo database,
so the table and chart are real, not screenshots. With a key it answers anything.

| Hard question | Clarification | Refusal |
|---|---|---|
| ![](docs/screenshots/01_hard_question.png) | ![](docs/screenshots/02_clarification.png) | ![](docs/screenshots/03_refusal.png) |

### Deploy on Streamlit Community Cloud (free)
1. Sign in at share.streamlit.io with GitHub, click **Create app**, pick this repo, branch `main`, main file `app/streamlit_app.py`.
2. Optional, for live mode: **Advanced settings → Secrets**, add `GEMINI_API_KEY = "your key"`. Without it the app runs in demo mode.

## Run it
```bash
pip install -r requirements.txt
cp .env.example .env              # add a free key from https://aistudio.google.com ("Get API key")
kaggle datasets download -d olistbr/brazilian-ecommerce -p data --unzip
python -m src.build_db            # CSVs -> data/olist.duckdb
streamlit run app/streamlit_app.py
uvicorn api.main:app              # POST /ask {"question": "..."}; GET /health
python -m evals.run_eval          # full 3-strategy eval;  --modes agent --every 6 for a 10-question subset
python -m evals.redteam
python -m evals.run_eval --modes agent --runs 3 --abstain-runs 1 --out evals/results_v2   # v2 eval
python -m evals.analyze_v2 evals/results_v2   # accuracy mean/std, stability, abstention, cost/latency
pytest -q                         # 20 offline tests (fake LLM + tiny fixture DB), no key needed
docker build -t olist-agent . && docker run -p 8000:8000 --env-file .env -v "$PWD/data:/app/data" olist-agent
```
**CI** (`.github/workflows/ci.yml`) runs ruff, pytest and a Docker build with a `/health` check on every push. A
10-question live eval job runs automatically once the repo has `GEMINI_API_KEY` and `KAGGLE_API_TOKEN` secrets. It fails if accuracy drops below 60%.

## Data
[Olist Brazilian E-Commerce Public Dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) by Olist,
licensed **CC BY-NC-SA 4.0**. The demo database in `demo/` is a derived copy (geolocation table removed) shared under
the same licence, for non-commercial use with attribution.

## CV bullets
- Built a text-to-SQL analytics agent from scratch (no frameworks) over a 9-table, 100K-order e-commerce database in DuckDB; it answers plain-English questions with auditable SQL, a table, a chart and an insight, served via FastAPI, Streamlit and Docker.
- Evaluated it like a product: 60 gold-SQL questions scored by execution match over 3 repeat runs (91.6% ± 1.7, 85% on hard questions), plus a 20-question abstention set where it clarified 10/10 ambiguous and refused 10/10 unanswerable questions with no false refusals.
- Hardened it for real users: SELECT-only guard, read-only sandboxed DB, row/time limits, 15/15 red-team prompt-injection cases passed; tracked cost (2 LLM calls, ~3.8K tokens per question) and latency (6.9 s median), with CI and a keyless demo mode.
