"""Summarise the v2 eval (repeat runs, abstention, ablation, cost/latency) with the current scorer.

Reads every *.jsonl under the given result folders, re-scores SQL with evals.scoring (no LLM calls),
separates provider failures (Gemini 5xx after retries) from model errors, and writes
evals/results_v2/report.json and report_runs.csv.
Usage: python -m evals.analyze_v2 evals/results_v2 evals/results_v2_ablation evals/results_v2_partial_flashlite31
"""
import json
import sys
from pathlib import Path

import pandas as pd

from evals.scoring import match
from src.db import run_sql

HERE = Path(__file__).parent


def load(dirs):
    qs = {json.loads(x)["id"]: json.loads(x) for x in (HERE / "questions.jsonl").read_text(encoding="utf-8").splitlines()}
    gold_cache = {}
    frames = []
    for d in dirs:
        for f in sorted(Path(d).glob("*.jsonl")):
            df = pd.read_json(f, lines=True)
            df["source"] = Path(d).name
            for i, r in df.iterrows():
                if r.should_abstain or not r.sql:
                    continue
                if r.id not in gold_cache:
                    gold_cache[r.id] = run_sql(qs[r.id]["gold_sql"])
                g, p = gold_cache[r.id], run_sql(r.sql)
                df.at[i, "correct"] = bool(p.ok and match(g.rows, len(g.columns), p.rows, len(p.columns)))
            frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    df["infra_error"] = df.exception.fillna("").astype(str).str.contains("LLM call failed")
    return df


def main(dirs):
    df = load(dirs)
    gold = df[~df.should_abstain & ~df.infra_error]
    runs = gold.groupby(["source", "mode", "run"]).agg(n=("id", "size"), accuracy=("correct", "mean"),
                                                        sql_error=("sql_error", "mean"),
                                                        false_abstain=("abstained", "mean")).reset_index()
    hard = gold[gold.tier == "hard"].groupby(["source", "mode", "run"]).correct.mean().rename("acc_hard")
    runs = runs.merge(hard.reset_index(), on=["source", "mode", "run"])
    runs.to_csv(Path(dirs[0]) / "report_runs.csv", index=False)
    rep = {"infra_errors_excluded": int(df.infra_error.sum()), "modes": {}}
    for (src, mode), g in runs.groupby(["source", "mode"]):
        rep["modes"][f"{src}/{mode}"] = {"runs": len(g), "accuracy_mean": round(g.accuracy.mean(), 4),
                                         "accuracy_std": round(g.accuracy.std(ddof=1), 4) if len(g) > 1 else None,
                                         "accuracy_min": round(g.accuracy.min(), 4), "accuracy_max": round(g.accuracy.max(), 4),
                                         "acc_hard_mean": round(g.acc_hard.mean(), 4), "n_per_run": int(g.n.mean())}
    # questions answered correctly in every run vs flaky
    ag = gold[(gold.source == Path(dirs[0]).name) & (gold["mode"] == "agent")]
    if len(ag):
        per_q = ag.groupby("id").correct.agg(["mean", "size"])
        rep["agent_question_stability"] = {"always_right": int((per_q["mean"] == 1).sum()),
                                           "always_wrong": int((per_q["mean"] == 0).sum()),
                                           "flaky": int(((per_q["mean"] > 0) & (per_q["mean"] < 1)).sum())}
    # abstention: positives = should-abstain questions; predictions = clarify or refuse
    ab = df[~df.infra_error & df.id.isin(df[df.should_abstain].id.unique().tolist() + gold.id.unique().tolist())]
    for (src, mode, run), g in ab.groupby(["source", "mode", "run"]):
        if not g.should_abstain.any():
            continue
        tp = int((g.should_abstain & g.abstained).sum())
        fp = int((~g.should_abstain & g.abstained).sum())
        fn = int((g.should_abstain & ~g.abstained).sum())
        amb = g[g.tier == "ambiguous"]
        una = g[g.tier == "unanswerable"]
        rep.setdefault("abstention", {})[f"{src}/{mode}/run{run}"] = {
            "precision": round(tp / (tp + fp), 4) if tp + fp else None, "recall": round(tp / (tp + fn), 4) if tp + fn else None,
            "tp": tp, "fp": fp, "fn": fn,
            "ambiguous_clarified": f"{int(amb.clarified.sum())}/{len(amb)}",
            "ambiguous_abstained": f"{int(amb.abstained.sum())}/{len(amb)}",
            "unanswerable_refused": f"{int(una.refused.sum())}/{len(una)}",
            "unanswerable_abstained": f"{int(una.abstained.sum())}/{len(una)}"}
    ok = df[~df.infra_error & (df.cache_hits == 0)]  # live calls only, for latency
    cost = df[~df.infra_error].groupby(["source", "mode"]).agg(llm_calls=("llm_calls", "mean"), in_tok=("input_tokens", "mean"),
                                                                out_tok=("output_tokens", "mean")).round(1)
    lat = ok.groupby(["source", "mode"]).seconds.describe(percentiles=[0.5, 0.9])[["count", "50%", "90%"]].round(2)
    cost = cost.join(lat)
    cost["tokens_per_1k_questions"] = ((cost.in_tok + cost.out_tok) * 1000).round(0)
    rep["cost_latency"] = {f"{s}/{m}": v for (s, m), v in cost.to_dict(orient="index").items()}
    out = Path(dirs[0]) / "report.json"
    out.write_text(json.dumps(rep, indent=2, default=str))
    print(json.dumps(rep, indent=2, default=str))


if __name__ == "__main__":
    main(sys.argv[1:] or [str(HERE / "results_v2")])
