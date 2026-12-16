# Text-to-SQL Analytics Agent: Olist e-commerce (DuckDB + Gemini)

Ask a business question in plain English. The agent writes and runs read-only SQL over the Olist Brazilian marketplace
database: 9 tables, ~100K orders, 2016–2018. It answers with a **table, a chart and a one-line insight**.
The agent loop is **written from scratch** (no LangChain or agent framework). It is evaluated on a 60-question
gold-SQL set and attacked with 15 red-team prompts.

**Stack:** Python · DuckDB · Google Gemini API (free tier, `gemini-3.1-flash-lite`) behind a provider-agnostic LLM interface ·
FastAPI · Streamlit + Plotly · Docker · GitHub Actions

## Results (all measured, see `evals/results/`)

### Accuracy on 60 questions (20 easy / 20 medium / 20 hard), scored by execution-result match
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
pytest -q                         # 19 offline tests (fake LLM + tiny fixture DB), no key needed
docker build -t olist-agent . && docker run -p 8000:8000 --env-file .env -v "$PWD/data:/app/data" olist-agent
```
**CI** (`.github/workflows/ci.yml`) runs ruff, pytest and a Docker build with a `/health` check on every push. A
10-question live eval job runs automatically once the repo has `GEMINI_API_KEY` and `KAGGLE_API_TOKEN` secrets. It fails if accuracy drops below 60%.

## CV bullets
- Built a text-to-SQL analytics agent from scratch (no frameworks) over a 9-table, 100K-order e-commerce database in DuckDB. It answers plain-English questions with SQL, a table, a chart and an insight, served via FastAPI, Streamlit and Docker.
- Designed a 60-question gold-SQL eval scored by execution match. Schema retrieval plus a tool-using self-correcting loop raised accuracy from 88.3% (zero-shot) to 91.7%, and from 65% to 75% on hard questions, with 0% SQL errors.
- Hardened the agent with a SELECT-only guard, read-only and sandboxed DB access, row and time limits, and backoff with caching for the Gemini free tier. It passed 15/15 prompt-injection red-team cases, with lint, tests and a Docker build in GitHub Actions CI.
