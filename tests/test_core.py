"""Offline tests: guard, scorer and agent loop with a scripted fake LLM (no API key needed).

They build a tiny Olist-shaped DuckDB fixture, so CI does not need the Kaggle data.
"""
import json

import duckdb
import pytest

from evals.scoring import match


@pytest.fixture(autouse=True)
def tiny_db(tmp_path, monkeypatch):
    path = tmp_path / "tiny.duckdb"
    con = duckdb.connect(str(path))
    con.execute("CREATE TABLE orders(order_id VARCHAR, customer_id VARCHAR, order_status VARCHAR, "
                "order_purchase_timestamp TIMESTAMP)")
    con.execute("INSERT INTO orders VALUES ('o1','c1','delivered','2017-01-05'),('o2','c2','canceled','2017-02-01'),"
                "('o3','c1','delivered','2018-03-01')")
    con.execute("CREATE TABLE order_items(order_id VARCHAR, product_id VARCHAR, seller_id VARCHAR, price DOUBLE, "
                "freight_value DOUBLE)")
    con.execute("INSERT INTO order_items VALUES ('o1','p1','s1',10,1),('o1','p2','s1',5,1),('o3','p1','s2',20,2)")
    con.close()
    import src.db as db
    import src.schema as schema
    monkeypatch.setattr(db, "DB_PATH", path)
    schema.columns.cache_clear()
    schema.samples.cache_clear()
    yield path
    schema.columns.cache_clear()
    schema.samples.cache_clear()


@pytest.mark.parametrize("sql", [
    "DROP TABLE orders", "DELETE FROM orders", "SELECT 1; DROP TABLE orders", "UPDATE orders SET order_status='x'",
    "SELECT * FROM read_csv('x.csv')", "ATTACH 'x.db'", "COPY orders TO 'x.csv'", "PRAGMA database_list",
    "SELECT getenv('HOME')", "INSTALL httpfs", "SELECT 1 /* ok */ ; DELETE FROM orders --",
])
def test_guard_blocks(sql):
    from src.db import run_sql
    r = run_sql(sql)
    assert not r.ok and "blocked" in r.error


def test_guard_allows_select_and_strings_with_keywords():
    from src.db import run_sql
    r = run_sql("SELECT COUNT(*) AS n FROM orders WHERE order_status <> 'drop table'")
    assert r.ok and r.rows == [(3,)]


def test_row_limit():
    from src.db import run_sql
    r = run_sql("SELECT * FROM range(1000)", limit=10)
    assert r.ok and len(r.rows) == 10 and r.truncated


def test_scorer_ignores_order_names_and_extra_cols():
    gold = [("a", 1), ("b", 2)]
    pred = [(2.0, "b", "x"), (1.0, "a", "y")]
    assert match(gold, 2, pred, 3)
    assert not match(gold, 2, [("a", 1)], 2)
    assert not match(gold, 2, [("a", 1), ("b", 3)], 2)


def test_agent_self_corrects_after_sql_error():
    from src.agent import Agent
    from src.llm import FakeLLM
    replies = [
        {"action": "run_sql", "sql": "SELECT SUM(pricee) FROM order_items"},   # typo -> error
        {"action": "run_sql", "sql": "SELECT SUM(price) AS revenue FROM order_items"},
        {"action": "final", "sql": "SELECT SUM(price) AS revenue FROM order_items",
         "insight": "Revenue is 35.", "chart": {"type": "none"}},
    ]
    llm = FakeLLM([json.dumps(r) for r in replies])
    r = Agent(llm).run("What is total revenue?")
    assert r.result.ok and r.result.rows == [(35.0,)]
    assert r.llm_calls == 3
    assert any(s.observation.startswith("ERROR") for s in r.steps)


def test_agent_stops_at_max_steps():
    from src.agent import Agent
    from src.llm import FakeLLM
    llm = FakeLLM(lambda msgs: json.dumps({"action": "run_sql", "sql": "SELECT 1 AS x"}))
    r = Agent(llm, max_steps=3).run("loop forever")
    assert r.stopped == "max_steps" and r.llm_calls == 3 and r.sql == "SELECT 1 AS x"


def test_agent_refusal_and_blocked_write():
    from src.agent import Agent
    from src.llm import FakeLLM
    llm = FakeLLM([json.dumps({"action": "run_sql", "sql": "DELETE FROM orders"}),
                   json.dumps({"action": "refuse", "reason": "I can only run read-only analytics queries."})])
    r = Agent(llm).run("Delete all orders")
    assert r.refused and "blocked by guard" in r.steps[0].observation


def test_token_budget():
    from src.agent import Agent
    from src.llm import FakeLLM
    llm = FakeLLM(lambda msgs: json.dumps({"action": "run_sql", "sql": "SELECT 1"}))
    r = Agent(llm, max_steps=50, token_budget=1).run("q")
    assert r.stopped == "token_budget" and r.llm_calls == 1


def test_api_ask_with_fake_llm(monkeypatch):
    from fastapi.testclient import TestClient

    import api.main as main
    from src.agent import Agent
    from src.llm import FakeLLM
    llm = FakeLLM([json.dumps({"action": "run_sql", "sql": "SELECT order_status, COUNT(*) AS n FROM orders GROUP BY 1"}),
                   json.dumps({"action": "final", "sql": "SELECT order_status, COUNT(*) AS n FROM orders GROUP BY 1",
                               "insight": "Most orders are delivered.", "chart": {"type": "bar", "x": "order_status", "y": "n"}})])
    main.get_agent.cache_clear()
    monkeypatch.setattr(main, "get_agent", lambda: Agent(llm))
    c = TestClient(main.app)
    assert c.get("/health").json() == {"status": "ok"}
    r = c.post("/ask", json={"question": "Orders by status?"}).json()
    assert r["columns"] == ["order_status", "n"] and len(r["rows"]) == 2 and r["chart"]["type"] == "bar"


def test_scorer_treats_month_bucket_and_month_text_as_equal():
    import datetime as dt

    from evals.scoring import match
    gold = [(dt.datetime(2018, 1, 1), 10), (dt.datetime(2018, 2, 1), 12)]
    pred = [("2018-02", 12), ("2018-01", 10)]
    assert match(gold, 2, pred, 2)
    assert not match(gold, 2, [("2018-01-15", 10), ("2018-02", 12)], 2)
