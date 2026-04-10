#!/usr/bin/env python3
"""
validate.py — Pre-submission validation for SQL Query Environment.

Checks all gates required by the OpenEnv hackathon rubric:
  1. Environment boots and /health returns 200
  2. /reset works for all 3 tasks
  3. /step executes queries and returns valid reward shape
  4. Grader scores are in [0.0, 1.0]
  5. Graders are deterministic (same query → same score)
  6. reset() produces clean state
  7. openenv.yaml structure valid
  8. Episode boundaries (steps_taken increments correctly)

Usage:
  python validate.py                     # assumes env running on localhost:7860
  python validate.py --url http://...    # custom URL
"""

import sys
import time
import argparse
import requests
import yaml

PASS = "\033[92m✓\033[0m"
FAIL = "\033[91m✗\033[0m"
WARN = "\033[93m!\033[0m"

results = []


def check(name: str, condition: bool, detail: str = "") -> bool:
    symbol = PASS if condition else FAIL
    print(f"  {symbol} {name}" + (f": {detail}" if detail else ""))
    results.append((name, condition))
    return condition


def call(url, method="GET", data=None, timeout=15):
    try:
        if method == "POST":
            r = requests.post(url, json=data or {}, timeout=timeout)
        else:
            r = requests.get(url, timeout=timeout)
        is_json = r.headers.get("content-type", "").startswith("application/json")
        return r.status_code, r.json() if is_json else {}
    except Exception as e:
        return None, str(e)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:7860", help="Environment base URL")
    args = parser.parse_args()
    base = args.url.rstrip("/")

    print(f"\n{'='*55}")
    print(f"  OpenEnv SQL Query Environment — Validation")
    print(f"  Target: {base}")
    print(f"{'='*55}\n")

    # ── Gate 1: Health ────────────────────────────────────────────────────────
    print("[ Gate 1 ] Server health")
    status, body = call(f"{base}/health")
    check("HTTP 200 from /health", status == 200, f"got {status}")
    check("status field = ok", body.get("status") == "ok", str(body.get("status")))
    print()

    # ── Gate 2: Reset for all tasks ───────────────────────────────────────────
    print("[ Gate 2 ] reset() for all tasks")
    for task_id in ["easy", "medium", "hard"]:
        status, body = call(f"{base}/reset", "POST", {"task_id": task_id})
        ok        = status == 200
        has_desc  = bool(body.get("task_description"))
        has_schema= bool(body.get("schema_info"))
        has_steps = body.get("steps_taken") == 0
        check(f"reset({task_id}) → 200",               ok,        f"got {status}")
        check(f"reset({task_id}) has task_description", has_desc)
        check(f"reset({task_id}) has schema_info",      has_schema)
        check(f"reset({task_id}) steps_taken=0",        has_steps, str(body.get("steps_taken")))
    print()

    # ── Gate 3: Step with valid queries ───────────────────────────────────────
    print("[ Gate 3 ] step() shape and reward range")

    test_queries = {
        "easy": (
            "SELECT name, email, signup_date FROM customers "
            "WHERE country='US' AND tier='vip' ORDER BY signup_date"
        ),
        "medium": (
            "SELECT p.category, "
            "SUM(oi.quantity*oi.unit_price) as total_revenue, "
            "COUNT(DISTINCT p.id) as distinct_products, "
            "AVG(r.rating) as avg_rating "
            "FROM products p "
            "JOIN order_items oi ON p.id=oi.product_id "
            "JOIN orders o ON oi.order_id=o.id "
            "LEFT JOIN reviews r ON p.id=r.product_id "
            "WHERE o.status='delivered' "
            "GROUP BY p.category "
            "HAVING total_revenue>500 "
            "ORDER BY total_revenue DESC"
        ),
        "hard": (
            "SELECT c.name, c.tier, c.country, "
            "COUNT(o.id) as order_count, "
            "COALESCE(SUM(o.total_amount),0) as lifetime_value "
            "FROM customers c "
            "LEFT JOIN orders o ON c.id=o.customer_id AND o.status!='cancelled' "
            "GROUP BY c.id,c.name,c.tier,c.country "
            "HAVING lifetime_value>500 "
            "ORDER BY lifetime_value DESC"
        ),
    }

    for task_id, query in test_queries.items():
        call(f"{base}/reset", "POST", {"task_id": task_id})
        status, body = call(f"{base}/step", "POST", {
            "sql_query":   query,
            "action_type": "execute",
        })
        reward = body.get("reward", {})
        score  = reward.get("score", -1)
        check(f"step({task_id}) → 200",               status == 200,                      f"got {status}")
        check(f"step({task_id}) reward.score in [0,1]", 0.0 <= score <= 1.0,              f"score={score}")
        check(f"step({task_id}) done is bool",         isinstance(body.get("done"), bool))
        check(f"step({task_id}) reward.reason not empty", bool(reward.get("reason")))
        check(f"step({task_id}) observation present",  "observation" in body)
        print(f"        → score={score:.3f}, reason={reward.get('reason','')[:70]}")
    print()

    # ── Gate 4: Determinism ───────────────────────────────────────────────────
    print("[ Gate 4 ] Grader determinism (same query → same score)")
    for task_id, query in test_queries.items():
        scores = []
        for _ in range(2):
            call(f"{base}/reset", "POST", {"task_id": task_id})
            _, body = call(f"{base}/step", "POST", {"sql_query": query, "action_type": "execute"})
            scores.append(body.get("reward", {}).get("score", -1))
        check(f"{task_id} grader deterministic", scores[0] == scores[1], f"scores={scores}")
    print()

    # ── Gate 5: Bad queries score low ────────────────────────────────────────
    print("[ Gate 5 ] Bad queries get low scores (< 0.5)")
    for task_id in ["easy", "medium", "hard"]:
        call(f"{base}/reset", "POST", {"task_id": task_id})
        _, body = call(f"{base}/step", "POST", {
            "sql_query":   "SELECT 42",
            "action_type": "execute",
        })
        score = body.get("reward", {}).get("score", 1.0)
        check(f"{task_id}: trivial query score < 0.5", score < 0.5, f"score={score}")
    print()

    # ── Gate 6: /state endpoint ───────────────────────────────────────────────
    print("[ Gate 6 ] /state endpoint")
    call(f"{base}/reset", "POST", {"task_id": "easy"})
    status, body = call(f"{base}/state")
    check("/state → 200",               status == 200)
    check("state has current_task_id",  "current_task_id" in body)
    check("state has steps_taken",      "steps_taken" in body)
    check("state has episode_done",     "episode_done" in body)
    print()

    # ── Gate 7: openenv.yaml structure ───────────────────────────────────────
    print("[ Gate 7 ] openenv.yaml structure")
    try:
        with open("openenv.yaml") as f:
            cfg = yaml.safe_load(f)
        check("openenv.yaml parseable",  True)
        check("has name field",          bool(cfg.get("name")))
        check("has version field",       bool(cfg.get("version")))
        check("has tasks list",          isinstance(cfg.get("tasks"), list))
        check("has 3+ tasks",            len(cfg.get("tasks", [])) >= 3,
              f"found {len(cfg.get('tasks', []))}")
        check("has action_space",        bool(cfg.get("action_space")))
        check("has observation_space",   bool(cfg.get("observation_space")))
    except FileNotFoundError:
        check("openenv.yaml found", False, "file not found in working directory")
    print()

    # ── Gate 8: Episode boundary — steps_taken increments ────────────────────
    print("[ Gate 8 ] Episode boundary — steps_taken increments")
    call(f"{base}/reset", "POST", {"task_id": "easy"})
    for i in range(1, 4):
        _, body = call(f"{base}/step", "POST", {
            "sql_query":   "SELECT 1",
            "action_type": "execute",
        })
        obs = body.get("observation", {})
        check(f"step {i}: steps_taken={i}", obs.get("steps_taken") == i,
              f"got {obs.get('steps_taken')}")
    print()

    # ── Summary ───────────────────────────────────────────────────────────────
    passed = sum(1 for _, ok in results if ok)
    total  = len(results)
    pct    = 100 * passed / total if total else 0

    print(f"{'='*55}")
    print(f"  Result: {passed}/{total} checks passed ({pct:.0f}%)")
    if passed == total:
        print(f"  \033[92m✓ ALL CHECKS PASSED — ready to submit!\033[0m")
    else:
        print(f"  \033[91m✗ {total - passed} check(s) failed — fix before submitting\033[0m")
    print(f"{'='*55}\n")

    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
