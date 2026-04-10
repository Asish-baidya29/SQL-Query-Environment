#!/usr/bin/env python3
"""
inference.py — Hackathon inference script for SQL Query Environment.

Mandatory stdout format (per OpenEnv hackathon rubric):
  [START] task=<task_name> env=<benchmark> model=<model_name>
  [STEP]  step=<n> action=<action_str> reward=<0.00> done=<true|false> error=<msg|null>
  [END]   success=<true|false> steps=<n> score=<score> rewards=<r1,r2,...,rn>

Environment variables (set before running):
  API_BASE_URL       — LLM API base URL        (default: https://api.openai.com/v1)
  MODEL_NAME         — Model identifier        (default: gpt-4o-mini)
  HF_TOKEN           — HuggingFace / API key   (required)
  ENV_URL            — Environment URL         (default: http://localhost:7860)

Usage:
  python inference.py
  python inference.py --task easy
  python inference.py --task all
"""

import os
import sys
import json
import time
import argparse
import requests
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

# ── Config ────────────────────────────────────────────────────────────────────
API_BASE_URL = os.getenv("API_BASE_URL", "https://api-inference.huggingface.co/v1")
MODEL_NAME   = os.getenv("MODEL_NAME", "meta-llama/Llama-3.1-8B-Instruct")
HF_TOKEN     = os.getenv("HF_TOKEN", "")
ENV_URL      = os.getenv("ENV_URL", "http://localhost:7860")

client = OpenAI(
    api_key=HF_TOKEN,
    base_url=API_BASE_URL,
)


MAX_STEPS   = 10
BENCHMARK   = "sql-query-env"

SYSTEM_PROMPT = """You are an expert SQL developer. You will be given a SQL task and a database schema.
Your job is to write a correct SQL SELECT query that satisfies the task requirements.

Rules:
- Only write SELECT queries (no INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE)
- Return ONLY the raw SQL query — no explanation, no markdown fences, no comments
- Use standard SQLite-compatible SQL syntax
- If a previous query returned an error or low score, carefully analyse the feedback and improve

Output format: raw SQL only, on a single line if possible."""


# ── Helpers ───────────────────────────────────────────────────────────────────

def call_env(endpoint: str, method: str = "GET", data: dict = None) -> dict:
    url = f"{ENV_URL}{endpoint}"
    try:
        if method == "POST":
            r = requests.post(url, json=data or {}, timeout=30)
        else:
            r = requests.get(url, timeout=30)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        print(f"[ERROR] Environment call failed ({endpoint}): {e}", file=sys.stderr)
        return {}


def call_llm(messages: list) -> str:
    """Call the LLM via OpenAI-compatible client and return response text."""
    try:
        response = client.chat.completions.create(
            model=MODEL_NAME,
            messages=messages,
            max_tokens=512,
            temperature=0.1,
        )
        return response.choices[0].message.content.strip()
    except Exception as e:
        print(f"[ERROR] LLM call failed: {e}", file=sys.stderr)
        return "SELECT 1"


def build_user_message(obs: dict, prev_result: dict = None) -> str:
    """Construct the prompt for the LLM from current observation + previous step feedback."""
    msg = f"Task: {obs.get('task_description', '')}\n\n"
    msg += f"Schema:\n{obs.get('schema_info', '')}\n"

    if prev_result:
        reward = prev_result.get("reward", {})
        msg += f"\nPrevious query score: {reward.get('score', 0):.3f}"
        msg += f"\nFeedback: {reward.get('reason', '')}"

        obs_prev = prev_result.get("observation", {})
        if obs_prev.get("error_message"):
            msg += f"\nSQL Error: {obs_prev['error_message']}"
        elif obs_prev.get("query_result"):
            qr = obs_prev["query_result"]
            msg += f"\nQuery returned {qr.get('row_count', 0)} rows"
            if qr.get("columns"):
                msg += f", columns: {qr['columns']}"
            if qr.get("rows") and len(qr["rows"]) > 0:
                msg += f"\nFirst rows: {qr['rows'][:3]}"

        if obs_prev.get("hint"):
            msg += f"\nHint: {obs_prev['hint']}"

    msg += "\n\nWrite the SQL query:"
    return msg


def emit(line: str):
    """Write a log line to stdout immediately."""
    print(line, flush=True)


# ── Task runner ───────────────────────────────────────────────────────────────

def run_task(task_id: str) -> dict:
    """Run the agent on one task. Returns summary dict."""

    # Reset environment
    obs_data = call_env("/reset", "POST", {"task_id": task_id})
    if not obs_data:
        # Emit mandatory [START] then [END] even on failure
        emit(f"[START] task={task_id} env={BENCHMARK} model={MODEL_NAME}")
        emit(f"[END] success=false steps=0 score=0.00 rewards=")
        return {"task_id": task_id, "final_score": 0.0, "steps": 0, "success": False}

    # ── [START] ──────────────────────────────────────────────────────────────
    emit(f"[START] task={task_id} env={BENCHMARK} model={MODEL_NAME}")

    messages    = [{"role": "system", "content": SYSTEM_PROMPT}]
    prev_result = None
    best_score  = 0.0
    step_rewards: list[float] = []
    step_num    = 0
    last_error  = None

    for step_num in range(1, MAX_STEPS + 1):
        # Build prompt and query LLM
        user_msg = build_user_message(obs_data, prev_result)
        messages.append({"role": "user", "content": user_msg})

        sql_query = call_llm(messages)
        messages.append({"role": "assistant", "content": sql_query})

        # Submit to environment
        step_result = call_env("/step", "POST", {
            "sql_query": sql_query,
            "action_type": "execute",
        })

        reward      = step_result.get("reward", {})
        score       = round(float(reward.get("score", 0.0)), 2)
        done        = bool(step_result.get("done", False))
        error_field = step_result.get("observation", {}).get("error_message", None)
        error_str   = error_field if error_field else "null"
        last_error  = error_str

        best_score = max(best_score, score)
        step_rewards.append(score)

        # ── [STEP] — exact format required by rubric ──────────────────────
        # action is the SQL (truncated to keep log readable), no newlines inside line
        action_safe = sql_query.replace("\n", " ").replace("\r", "")[:300]
        emit(
            f"[STEP] step={step_num} action={action_safe} "
            f"reward={score:.2f} done={'true' if done else 'false'} "
            f"error={error_str}"
        )

        prev_result = step_result
        obs_data    = step_result.get("observation", obs_data)

        if done:
            break

    # ── [END] — exact format required by rubric ───────────────────────────
    rewards_str = ",".join(f"{r:.2f}" for r in step_rewards)
    success     = best_score >= 0.9
    emit(
        f"[END] success={'true' if success else 'false'} "
        f"steps={step_num} score={best_score:.2f} rewards={rewards_str}"
    )

    return {
        "task_id":     task_id,
        "final_score": best_score,
        "steps":       step_num,
        "success":     success,
    }


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="SQL Query Env — Hackathon inference script")
    parser.add_argument(
        "--task", default="all",
        choices=["all", "easy", "medium", "hard"],
        help="Which task(s) to run (default: all)",
    )
    args = parser.parse_args()

    # Verify environment is reachable
    health = call_env("/health")
    if not health:
        print("[ERROR] Cannot reach environment. Is it running on ENV_URL?", file=sys.stderr)
        sys.exit(1)

    tasks   = ["easy", "medium", "hard"] if args.task == "all" else [args.task]
    results = []

    for task_id in tasks:
        print(f"\n{'='*60}", file=sys.stderr)
        print(f"  Task: {task_id}", file=sys.stderr)
        print(f"{'='*60}", file=sys.stderr)

        result = run_task(task_id)
        results.append(result)
        time.sleep(1)   # brief pause between tasks

    # Human-readable summary to stderr (not captured in structured logs)
    print("\n=== SUMMARY ===", file=sys.stderr)
    total = 0.0
    for r in results:
        mark = "✓" if r["success"] else "✗"
        print(
            f"  {mark} {r['task_id']:8s}  score={r['final_score']:.2f}  steps={r['steps']}",
            file=sys.stderr,
        )
        total += r["final_score"]

    avg = total / len(results) if results else 0.0
    print(f"\n  Average score: {avg:.2f}", file=sys.stderr)
    print(f"  Model: {MODEL_NAME}", file=sys.stderr)
    print(f"  Endpoint: {API_BASE_URL}", file=sys.stderr)


if __name__ == "__main__":
    main()
