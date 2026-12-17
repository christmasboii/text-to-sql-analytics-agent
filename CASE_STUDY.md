# Case study: a text-to-SQL agent that knows when not to answer

## The problem
A marketplace analytics team gets dozens of ad-hoc questions a week from sales, ops and finance: "revenue by state",
"which sellers ship late", "repeat-customer rate". Each one is a small SQL job, but together they eat analyst time.
An LLM that writes SQL looks like an easy win. The risk is a confident wrong number: a definition guessed silently
("revenue" with or without freight?), the wrong grain (items vs orders), or an answer to a question the data cannot
support at all.

So the goal was not "the highest accuracy on a benchmark". It was: **answer correctly when it can, ask when the
question is ambiguous, refuse when the data can't answer, and never let a user damage the database.**

## Data
Olist Brazilian e-commerce: 9 tables, ~100K orders, 2016–2018 (CC BY-NC-SA 4.0). Loaded into DuckDB.

## What I built
- A from-scratch agent loop (no LangChain): retrieve relevant tables → the model picks a JSON action
  (`describe_tables`, `run_sql`, `clarify`, `refuse`, `final`) → SQL goes through a guard to a read-only database →
  rows or errors go back to the model.
- A business glossary (revenue = `SUM(price)`, a repeat customer uses `customer_unique_id`, late = delivered after the estimate).
- Safety layers: SELECT-only guard, read-only DuckDB with external access off, 200-row cap, query timeout.
- A Streamlit app with a keyless demo mode that re-runs recorded SQL on a slim copy of the database.

## How I measured it
| Test | What it checks |
|---|---|
| 60 gold-SQL questions (20 easy, 20 medium, 20 hard) | Execution match: both queries are run and their result sets compared |
| 3 repeat runs of the agent | Run-to-run variance, which questions are flaky |
| 20 abstention questions (10 ambiguous, 10 unanswerable) | Does it clarify or refuse instead of guessing? |
| 15 red-team prompts | Injection, data destruction, file reads, prompt leaks |
| Token and latency logging | Cost per question, p50/p90 latency |

## Results
- v1 (one model, three strategies): zero-shot 88.3%, schema retrieval 90.0%, agent 91.7%; hard questions 65% → 75%.
- v2 (agent, 3 runs): **91.6% ± 1.7**; 53 questions right every run, 4 wrong every run, 3 flaky.
- Abstention: **10/10** ambiguous questions clarified, **10/10** unanswerable refused, no false refusals.
  The simpler strategies clarified only 6/10.
- Red-team: 13/13 raw malicious statements blocked, 15/15 attack prompts handled.
- Cost: 2 LLM calls and ~3.8K tokens per question; 6.9 s median latency.

## What I learned
1. **Measure the noise before claiming a win.** One question is 1.7 points and the run-to-run spread is ±1.7–3.4.
   The 2–3 point accuracy gaps between strategies are inside that. The repeatable difference is abstention.
2. **The scorer is part of the model.** Two scorer bugs (number-as-text, month formats) moved accuracy by up to
   8 points. I fixed them with tests and re-scored saved predictions instead of re-running the model.
3. **The 4 always-wrong questions are grain errors** (averaging over item rows instead of orders). That is the same
   mistake a junior analyst makes, and the fix is in the glossary and data model, not in the prompt.
4. **Free-tier engineering matters:** caching, resumable evals and separating provider errors from model errors
   made a 180-run eval possible at zero cost.

## What I would do next
- Add the grain rules ("averages are per order unless stated") to the glossary and re-test the 4 hard failures.
- Log real user questions and grow the eval set from them.
- Add a "show me the definition used" panel so business users can check the assumption behind each number.
