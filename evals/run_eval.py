"""Score zero-shot vs schema-retrieval vs agent (self-correction) on the 60-question set.

python -m evals.run_eval                     # all modes, all questions
python -m evals.run_eval --modes agent --limit 5   # quick subset (used in CI)
"""
import argparse
import json
import time
from pathlib import Path

import pandas as pd

from evals.scoring import match
from src.agent import Agent
from src.db import run_sql
from src.llm import default_llm

HERE = Path(__file__).parent


def load_questions(limit=None, ids=None):
    qs = [json.loads(line) for line in (HERE / "questions.jsonl").read_text(encoding="utf-8").splitlines()]
    if ids:
        qs = [q for q in qs if q["id"] in ids]
    return qs[:limit] if limit else qs


def main(argv=None) -> pd.DataFrame:
    ap = argparse.ArgumentParser()
    ap.add_argument("--modes", default="zero_shot,retrieval,agent")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--every", type=int, default=1, help="take every n-th question (stratified subset)")
    ap.add_argument("--out", default=str(HERE / "results"))
    a = ap.parse_args(argv)
    qs = load_questions(a.limit)[:: a.every]
    out = Path(a.out)
    out.mkdir(exist_ok=True)
    agent = Agent(default_llm())
    rows = []
    for mode in a.modes.split(","):
        recs = []
        for q in qs:
            gold = run_sql(q["gold_sql"])
            t = time.time()
            try:
                r = agent.answer(q["question"], mode)
                err = None
            except Exception as e:  # noqa: BLE001 - record and continue
                r, err = None, str(e)[:300]
            ok = bool(r and r.result and r.result.ok and
                      match(gold.rows, len(gold.columns), r.result.rows, len(r.result.columns)))
            rec = {"id": q["id"], "tier": q["tier"], "mode": mode, "correct": ok,
                   "sql_error": bool(r and r.result is not None and not r.result.ok),
                   "no_sql": bool(r is None or r.result is None), "exception": err,
                   "llm_calls": r.llm_calls if r else 0,
                   "tokens": (r.input_tokens + r.output_tokens) if r else 0,
                   "steps": len(r.steps) if r else 0,
                   "self_corrections": sum(1 for s in r.steps if s.observation.startswith("ERROR")) if r else 0,
                   "seconds": round(time.time() - t, 1), "sql": r.sql if r else None}
            recs.append(rec)
            print(f"[{mode}] q{q['id']:>2} {q['tier']:<6} {'OK ' if ok else 'BAD'} calls={rec['llm_calls']}")
        pd.DataFrame(recs).to_json(out / f"{mode}.jsonl", orient="records", lines=True)
        rows.extend(recs)
    df = pd.DataFrame(rows)
    summ = df.groupby("mode").agg(
        n=("id", "size"), accuracy=("correct", "mean"), sql_error_rate=("sql_error", "mean"),
        avg_llm_calls=("llm_calls", "mean"), avg_tokens=("tokens", "mean"), avg_seconds=("seconds", "mean"))
    tiers = df.pivot_table(index="mode", columns="tier", values="correct", aggfunc="mean").add_prefix("acc_")
    summ = summ.join(tiers).round(3)
    summ.to_csv(out / "summary.csv")
    print(summ.to_string())
    return summ


if __name__ == "__main__":
    main()
