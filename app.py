"""
SQL Query Environment — FastAPI Server.

Exposes OpenEnv-compatible REST endpoints:
  POST /reset
  POST /step
  GET  /state
  GET  /health
  GET  /schema
"""

import os
from typing import Optional
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from env.environment import SQLQueryEnvironment
from env.models import Action, Observation, Reward, EnvironmentState

app = FastAPI(
    title="SQL Query Environment",
    description=(
        "OpenEnv-compatible environment for training and evaluating AI agents on SQL tasks. "
        "Agents write SQL queries against a realistic e-commerce database."
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global environment instance (single-session for HF Space demo)
# In production use per-session instances
_env: Optional[SQLQueryEnvironment] = None


def get_env() -> SQLQueryEnvironment:
    global _env
    if _env is None:
        _env = SQLQueryEnvironment(task_id="easy")
        _env.reset()
    return _env


class ResetRequest(BaseModel):
    task_id: Optional[str] = "easy"


class StepRequest(BaseModel):
    sql_query: str = ""
    action_type: str = "execute"


@app.get("/health")
def health():
    """Health check endpoint."""
    return {"status": "ok", "environment": "sql-query-env", "version": "1.0.0"}


@app.post("/reset", response_model=Observation)
def reset(request: Optional[ResetRequest] = None):
    """
    Reset the environment.
    
    Args:
        task_id: One of 'easy', 'medium', 'hard' (default: 'easy')
    
    Returns:
        Initial observation with task description and schema.
    """
    task_id = "easy"
    if request and request.task_id:
        if request.task_id not in ("easy", "medium", "hard"):
            raise HTTPException(status_code=400, detail="task_id must be one of: easy, medium, hard")
        task_id = request.task_id

    env = get_env()
    obs = env.reset(task_id=task_id)
    return obs


@app.post("/step")
def step(request: StepRequest):
    """
    Take a step in the environment by submitting a SQL query.

    Args:
        sql_query: The SQL query string to execute
        action_type: 'execute' (default), 'explain', or 'reset_task'

    Returns:
        observation, reward, done, info
    """
    env = get_env()
    action = Action(sql_query=request.sql_query, action_type=request.action_type)
    obs, reward, done, info = env.step(action)
    return {
        "observation": obs.model_dump(),
        "reward": reward.model_dump(),
        "done": done,
        "info": info,
    }


@app.get("/state", response_model=EnvironmentState)
def state():
    """Get the current full environment state."""
    env = get_env()
    return env.state()


@app.get("/schema")
def get_schema():
    """Return the database schema info."""
    from tasks.task_definitions import SCHEMA_INFO, TASKS
    return {
        "schema": SCHEMA_INFO,
        "tasks": {
            tid: {
                "description": t.description,
                "difficulty": t.difficulty,
                "hint": t.hint,
            }
            for tid, t in TASKS.items()
        }
    }


@app.get("/")
def root():
    """Root endpoint with environment info."""
    return {
        "name": "SQL Query Environment",
        "description": "OpenEnv environment for SQL query tasks",
        "endpoints": {
            "POST /reset": "Reset environment, params: {task_id: easy|medium|hard}",
            "POST /step": "Submit SQL query, params: {sql_query, action_type}",
            "GET /state": "Get current state",
            "GET /schema": "Get DB schema and task descriptions",
            "GET /health": "Health check",
        },
        "tasks": ["easy", "medium", "hard"],
    }


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 7860))
    uvicorn.run("app:app", host="0.0.0.0", port=port, reload=False)
