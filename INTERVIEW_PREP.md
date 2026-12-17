# Interview prep: text-to-SQL analytics agent

## 30-second pitch
I built an agent that turns business questions into SQL over a 100K-order e-commerce database. I wrote the agent
loop myself, tested it on 60 gold-SQL questions over three repeat runs (91.6% ± 1.7), and, most importantly,
measured whether it asks back or refuses when it should: it clarified 10/10 ambiguous questions and refused 10/10
unanswerable ones. It is locked down so it can only read, and it passed 15/15 red-team attacks.

## Likely questions and my answers

**Why not use LangChain or a framework?**
The loop is about 240 lines. Writing it myself meant I could control every step: the JSON action format, retries,
token budget, and the clarify/refuse actions. It also made it testable with a fake LLM, so CI runs with no API key.

**How do you score SQL? Two different queries can both be right.**
I don't compare SQL text. I run both the gold query and the model's query and compare the results: same row count,
and every gold column has a matching predicted column (same values, order ignored, numbers to 2 dp, labels
normalised). Extra columns are fine.

**Your accuracy went from 88% to 92%. Is that real?**
Not by itself. With 60 questions, one question is 1.7 points, and across three runs the agent varied by ±1.7 points (±3.4 before I re-ran the calls the provider had dropped).
So I don't claim an accuracy win between strategies. The repeatable difference is abstention: 10/10 ambiguous
questions handled vs 6/10 for the simpler strategies, and better hard-question accuracy.

**What does the agent still get wrong?**
Four questions fail in every run. All are grain errors: averaging over order items instead of orders, or computing
a share over reviews instead of orders. The fix is a glossary rule about grain, which is a data-modelling problem.

**How do you stop it from deleting data or leaking secrets?**
Four layers. A guard allows one SELECT or WITH statement only, after stripping comments and strings, and blocks
file and settings functions. DuckDB is opened read-only with external access off. Results are capped at 200 rows
and queries time out. The prompt treats the user's question as data. I tested it with 13 raw malicious SQL
statements and 15 attack prompts.

**What about cost and latency?**
About 2 LLM calls and 3.8K tokens per question; 6.9 s median, 15.4 s p90. On a paid tier that is a small fraction
of a cent per question, against minutes of analyst time.

**What went wrong while building it?**
The free tier. One model took 30 s per call, quotas ran out mid-eval, and some calls returned 503. I added a
response cache, resumable evals, and an `infra_error` category so provider failures are not counted as wrong
answers (10 of 180 calls). I also found two scorer bugs that changed accuracy by several points.

**How would you put this in front of a real team?**
Start with a fixed set of trusted tables and a glossary agreed with finance. Show the SQL and the definition used
with every answer. Log every question, review failures weekly, and grow the eval set from real questions.

## Numbers to remember
- 60 gold questions, 3 runs: 91.6% ± 1.7; hard 85%
- 53 always right, 4 always wrong, 3 flaky
- Abstention: 10/10 clarified, 10/10 refused, precision 1.0
- Red-team: 13/13 raw SQL blocked, 15/15 prompts handled
- 2 calls, ~3.8K tokens, 6.9 s median per question
