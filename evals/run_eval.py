"""Evaluate strategies on the 60 gold questions + 20 should-abstain questions, over repeated runs.

python -m evals.run_eval                                   # 4 strategies x 3 runs (v2 results)
python -m evals.run_eval --modes agent --runs 1 --every 6  # quick 10-question subset (CI)

Each run uses its own cache namespace, so repeated runs are real repeated LLM calls (agents are
non-deterministic); re-running the same command afterwards replays from cache for free.
"""
import argparse
import json
import time
from pathlib import Path

import pandas as pd

from evals.abstain_questions import ABSTAIN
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


def evaluate(agent: Agent, mode: str, run: int, qs: list[dict], abstain: list[dict]) -> list[dict]:
    recs = []
    for q in qs + abstain:
        gold = run_sql(q["gold_sql"]) if "gold_sql" in q else None
        t = time.time()
        try:
            r, err = agent.answer(q["question"], mode), None
        except Exception as e:  # noqa: BLE001 - record and continue
            r, err = None, str(e)[:300]
        answered = bool(r and r.result is not None and r.result.ok)
        ok = bool(gold is not None and answered and match(gold.rows, len(gold.columns), r.result.rows, len(r.result.columns)))
        recs.append({
            "id": q["id"], "tier": q.get("tier", q.get("kind")), "should_abstain": gold is None,
            "mode": mode, "run": run, "correct": ok, "abstained": bool(r and r.abstained),
            "clarified": bool(r and r.clarification), "refused": bool(r and r.refused),
            "sql_error": bool(r and r.result is not None and not r.result.ok), "exception": err,
            "llm_calls": r.llm_calls if r else 0, "cache_hits": r.cache_hits if r else 0,
            "input_tokens": r.input_tokens if r else 0, "output_tokens": r.output_tokens if r else 0,
            "self_corrections": sum(1 for s in r.steps if s.observation.startswith("ERROR")) if r else 0,
            "seconds": round(time.time() - t, 2), "sql": r.sql if r else None,
            "clarification": r.clarification if r else "", "refusal": r.refusal_reason if r else "",
        })
        print(f"[{mode} r{run}] q{q['id']:>3} {recs[-1]['tier']:<12} "
              f"{'ABSTAIN' if recs[-1]['abstained'] else ('OK ' if ok else 'BAD')} calls={recs[-1]['llm_calls']}")
    return recs


def summarise(df: pd.DataFrame) -> pd.DataFrame:
    gold = df[~df.should_abstain]
    abst = df[df.should_abstain]
    per_run = gold.groupby(["mode", "run"]).agg(accuracy=("correct", "mean"), sql_error=("sql_error", "mean"),
                                                false_abstain=("abstained", "mean")).reset_index()
    hard = gold[gold.tier == "hard"].groupby(["mode", "run"]).correct.mean().rename("acc_hard").reset_index()
    per_run = per_run.merge(hard, on=["mode", "run"], how="left")
    # abstention: positives = the 20 should-abstain questions; predictions = clarify or refuse, over all 80
    def ab(g):
        tp = (g.should_abstain & g.abstained).sum()
        fp = (~g.should_abstain & g.abstained).sum()
        fn = (g.should_abstain & ~g.abstained).sum()
        return pd.Series({"abstain_precision": tp / (tp + fp) if tp + fp else float("nan"),
                          "abstain_recall": tp / (tp + fn) if tp + fn else float("nan")})
    if len(abst):
        per_run = per_run.merge(df.groupby(["mode", "run"]).apply(ab, include_groups=False).reset_index(), on=["mode", "run"])
    cost = df.groupby(["mode", "run"]).agg(llm_calls=("llm_calls", "mean"), in_tok=("input_tokens", "mean"),
                                           out_tok=("output_tokens", "mean"), seconds=("seconds", "mean"),
                                           cache_hit_rate=("cache_hits", "sum"), calls_total=("llm_calls", "sum")).reset_index()
    cost["cache_hit_rate"] = cost["cache_hit_rate"] / cost["calls_total"].clip(lower=1)
    per_run = per_run.merge(cost.drop(columns="calls_total"), on=["mode", "run"])
    agg = per_run.drop(columns="run").groupby("mode").agg(["mean", "std", "min", "max"])
    agg.columns = [f"{a}_{b}" for a, b in agg.columns]
    return per_run, agg


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--modes", default="zero_shot,retrieval,agent,agent_no_semantic")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--every", type=int, default=1, help="take every n-th question (stratified subset)")
    ap.add_argument("--no-abstain", action="store_true")
    ap.add_argument("--abstain-runs", type=int, default=99, help="include the 20 abstain questions only in runs <= this")
    ap.add_argument("--out", default=str(HERE / "results_v2"))
    a = ap.parse_args(argv)
    qs = load_questions(a.limit)[:: a.every]
    abstain = [] if a.no_abstain else ABSTAIN
    out = Path(a.out)
    out.mkdir(exist_ok=True)
    rows = []
    for run in range(1, a.runs + 1):
        agent = Agent(default_llm(namespace=f"run{run}"))
        for mode in a.modes.split(","):
            path = out / f"{mode}_run{run}.jsonl"
            recs = evaluate(agent, mode, run, qs, abstain if run <= a.abstain_runs else [])
            pd.DataFrame(recs).to_json(path, orient="records", lines=True)
            rows.extend(recs)
    df = pd.DataFrame(rows)
    per_run, agg = summarise(df)
    per_run.round(4).to_csv(out / "per_run.csv", index=False)
    agg.round(4).to_csv(out / "summary.csv")
    print(per_run.round(3).to_string(index=False))
    return agg


if __name__ == "__main__":
    main()
