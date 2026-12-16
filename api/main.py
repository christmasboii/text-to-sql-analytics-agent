"""FastAPI service: POST /ask -> SQL, result table, chart spec and a one-line insight.

Run: uvicorn api.main:app --reload
"""
from __future__ import annotations

from functools import lru_cache

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from src.agent import Agent
from src.llm import default_llm

app = FastAPI(title="Olist text-to-SQL analytics agent", version="1.0")


class AskRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=500)
    mode: str = Field("agent", pattern="^(agent|retrieval|zero_shot)$")


class AskResponse(BaseModel):
    question: str
    sql: str | None
    columns: list[str]
    rows: list[list]
    truncated: bool
    insight: str
    chart: dict
    refused: bool
    refusal_reason: str
    error: str | None
    llm_calls: int
    tokens: int
    steps: list[dict]


@lru_cache(maxsize=1)
def get_agent() -> Agent:
    return Agent(default_llm())


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest) -> AskResponse:
    try:
        r = get_agent().answer(req.question, req.mode)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    d = r.to_dict()
    res = d["result"] or {"columns": [], "rows": [], "error": None, "truncated": False}
    return AskResponse(
        question=r.question, sql=r.sql, columns=res["columns"], rows=res["rows"], truncated=res["truncated"],
        insight=r.insight, chart=r.chart, refused=r.refused, refusal_reason=r.refusal_reason,
        error=res["error"], llm_calls=r.llm_calls, tokens=r.input_tokens + r.output_tokens,
        steps=[{"action": s["action"], "detail": s["detail"][:500]} for s in d["steps"]],
    )
