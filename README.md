# SQL Query Environment — OpenEnv Hackathon Submission

## What Does This Hackathon Want?

The OpenEnv hackathon asks you to build an **AI agent environment** where a language model (LLM) learns to write SQL queries. Specifically:

1. **An environment server** (FastAPI app) that runs SQL tasks against a SQLite database and scores the LLM's queries.
2. **An inference script** (`inference.py`) that drives an LLM through the environment and emits structured logs in an exact format.
3. **A validation script** (`validate.py`) that proves your environment meets all 8 rubric gates before submission.
4. **An `openenv.yaml`** that formally describes your environment's structure.

The LLM acts as an agent: it receives a SQL task + schema, writes a query, gets a score (0–1), and can try again up to 10 times per task. There are 3 tasks: **easy**, **medium**, and **hard**.

---

## Project Structure

```
sql_hackathon/
├── app.py                    # FastAPI environment server (entry point)
├── inference.py              # ← UPDATED: hackathon-compliant agent runner
├── validate.py               # ← UPDATED: full 8-gate validation
├── openenv.yaml              # Environment spec (unchanged)
├── requirements.txt          # ← UPDATED: added pyyaml
├── Dockerfile                # Container spec (unchanged)
├── env/
│   ├── __init__.py
│   ├── environment.py        # Core SQL environment logic
│   └── models.py             # Pydantic data models
└── tasks/
    ├── __init__.py
    └── task_definitions.py   # Task descriptions + SQL graders
```

---

## What Changed (and Why)

### `inference.py` — Complete rewrite to match rubric
The hackathon mandates an **exact stdout format**. The old version emitted JSON blobs; this version emits the required plain-text lines:

```
[START] task=easy env=sql-query-env model=gpt-4o-mini
[STEP]  step=1 action=SELECT name... reward=0.00 done=false error=null
[STEP]  step=2 action=SELECT name... reward=1.00 done=true error=null
[END]   success=true steps=2 score=1.00 rewards=0.00,1.00
```

Key changes:
- `[START]` / `[STEP]` / `[END]` plain-text format (not JSON)
- `reward` and `score` always 2 decimal places
- `done` / `success` lowercase `true`/`false`
- `error` field is `null` when no error, otherwise the raw error string
- All fields on a single line (no embedded newlines)
- Uses `OpenAI` client with `API_BASE_URL` / `MODEL_NAME` / `HF_TOKEN` env vars

### `validate.py` — Minor cleanup + all 8 gates verified
The original was nearly complete. Updates:
- Cleaned up formatting and improved messages
- Ensured Gate 7 gives a clear message if `openenv.yaml` is not in the working directory

### `requirements.txt` — Added `pyyaml`
`validate.py` imports `yaml` but it wasn't in requirements.

---

## Quick Start

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Set environment variables
```bash
export API_BASE_URL="https://api.openai.com/v1"   # or your custom endpoint
export MODEL_NAME="gpt-4o-mini"                    # or your model
export HF_TOKEN="sk-..."                           # your API key
export ENV_URL="http://localhost:7860"             # where the env server runs
```

### 3. Start the environment server
```bash
python -m uvicorn app:app --host 0.0.0.0 --port 7860
```

### 4. Validate (in a second terminal, from the project root)
```bash
python validate.py
```
All 8 gates should pass ✓

### 5. Run the agent
```bash
python inference.py             # runs all 3 tasks
python inference.py --task easy # runs only easy
```

---

## Running with Docker

```bash
docker build -t sql-query-env .
docker run -p 7860:7860 sql-query-env
```

Then run `validate.py` and `inference.py` against `http://localhost:7860`.

---

## Tasks

| Task   | Description |
|--------|-------------|
| easy   | Find US VIP customers, return name/email/signup_date, ordered by date |
| medium | Per-category revenue (delivered orders only), distinct products, avg rating; HAVING > 500 |
| hard   | Fix a broken GROUP BY query; add tier/country; LEFT JOIN for zero-order customers |

## Scoring

Each task is scored 0.0 → 1.0. The agent gets up to 10 attempts per task.
A score ≥ 0.9 counts as success. The hackathon evaluates average score across all tasks.
