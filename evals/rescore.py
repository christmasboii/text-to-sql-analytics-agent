"""Re-score saved predictions with the current scorer (no LLM calls): python -m evals.rescore"""
import json
from pathlib import Path

import pandas as pd

from evals.scoring import match
from src.db import run_sql

HERE = Path(__file__).parent


def main(out=HERE / "results") -> None:
    lines = (HERE / "questions.jsonl").read_text(encoding="utf-8").splitlines()
    qs = {json.loads(line)["id"]: json.loads(line) for line in lines}
    frames = []
    for f in sorted(out.glob("*.jsonl")):
        d = pd.read_json(f, lines=True)
        if "correct" not in d:
            continue
        old = d["correct"].copy()
        for i, r in d.iterrows():
            g = run_sql(qs[r["id"]]["gold_sql"])
            p = run_sql(r["sql"]) if r["sql"] else None
            d.at[i, "correct"] = bool(p and p.ok and match(g.rows, len(g.columns), p.rows, len(p.columns)))
        changed = d.loc[old != d["correct"], "id"].tolist()
        print(f"{f.stem}: {old.mean():.3f} -> {d['correct'].mean():.3f}  changed: {changed}")
        d.to_json(f, orient="records", lines=True)
        frames.append(d)
    df = pd.concat(frames)
    summ = df.groupby("mode").agg(n=("id", "size"), accuracy=("correct", "mean"), sql_error_rate=("sql_error", "mean"),
                                  avg_llm_calls=("llm_calls", "mean"), avg_tokens=("tokens", "mean"))
    summ = summ.join(df.pivot_table(index="mode", columns="tier", values="correct", aggfunc="mean").add_prefix("acc_")).round(3)
    summ.to_csv(out / "summary.csv")
    print(summ.to_string())


if __name__ == "__main__":
    main()
