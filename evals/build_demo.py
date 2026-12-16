"""Build demo/answers.json: recorded agent answers for the keyless demo mode of the Streamlit app.

Picks gold questions the agent answered correctly in every v2 run (mixed tiers) plus some
ambiguous / unanswerable questions with the agent's recorded clarification or refusal.
No LLM calls: python -m evals.build_demo
"""
import json
from pathlib import Path

import pandas as pd

from evals.abstain_questions import AMBIGUOUS, UNANSWERABLE

ROOT = Path(__file__).resolve().parents[1]


def main():
    qs = {json.loads(x)["id"]: json.loads(x) for x in (ROOT / "evals/questions.jsonl").read_text(encoding="utf-8").splitlines()}
    d = pd.concat([pd.read_json(f, lines=True) for f in sorted((ROOT / "evals/results_v2").glob("agent_run*.jsonl"))])
    gold = d[~d.should_abstain & d.sql.notna()]
    always = gold.groupby("id").correct.all()
    picks = []
    for tier, k in [("easy", 4), ("medium", 5), ("hard", 6)]:
        ids = [i for i in always[always].index if qs[i]["tier"] == tier][:: 2][:k]
        for i in ids:
            r = gold[(gold.id == i) & gold.correct].iloc[0]
            picks.append({"question": qs[i]["question"], "tier": tier, "sql": r.sql})
    r1 = d[d.should_abstain & (d.run == 1)]
    texts = {101 + j: q for j, q in enumerate(AMBIGUOUS)} | {201 + j: q for j, q in enumerate(UNANSWERABLE)}
    for _, r in r1.iterrows():
        if r.id in (101, 102, 105, 201, 203, 206) and (r.clarification or r.refusal):
            picks.append({"question": texts[r.id], "tier": "ambiguous" if r.id < 200 else "unanswerable",
                          "clarification": r.clarification or "", "refusal": r.refusal or ""})
    out = ROOT / "demo" / "answers.json"
    out.write_text(json.dumps(picks, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(picks)} demo answers -> {out}")


if __name__ == "__main__":
    main()
