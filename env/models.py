"""
Pydantic models for the SQL Query Environment.
Defines typed Action, Observation, and Reward models per OpenEnv spec.
"""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class Action(BaseModel):
    """Agent action: submit a SQL query or control action."""
    sql_query: str = Field(default="", description="SQL query string to execute")
    action_type: str = Field(
        default="execute",
        description="One of: execute, explain, reset_task"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "sql_query": "SELECT * FROM customers LIMIT 10",
                "action_type": "execute"
            }
        }


class QueryResult(BaseModel):
    """Result of a SQL query execution."""
    columns: List[str] = Field(default_factory=list)
    rows: List[List[Any]] = Field(default_factory=list)
    row_count: int = Field(default=0)
    execution_time_ms: float = Field(default=0.0)


class Observation(BaseModel):
    """Agent observation after an action."""
    task_id: str = Field(description="Current task identifier: easy | medium | hard")
    task_description: str = Field(description="Natural language description of what the agent must do")
    schema_info: str = Field(description="Database schema available to the agent")
    query_result: Optional[QueryResult] = Field(default=None, description="Result of the last executed query")
    error_message: Optional[str] = Field(default=None, description="SQL error if query failed")
    steps_taken: int = Field(default=0, description="Number of steps taken in this episode")
    max_steps: int = Field(default=10, description="Maximum steps allowed")
    last_action_type: Optional[str] = Field(default=None)
    hint: Optional[str] = Field(default=None, description="Optional hint after multiple failures")

    class Config:
        json_schema_extra = {
            "example": {
                "task_id": "easy",
                "task_description": "Find the top 5 customers by total order value.",
                "schema_info": "customers(id, name, email), orders(id, customer_id, total)",
                "query_result": None,
                "error_message": None,
                "steps_taken": 0,
                "max_steps": 10
            }
        }


class Reward(BaseModel):
    """Reward signal for the agent."""
    score: float = Field(ge=0.0, le=1.0, description="Task completion score between 0.0 and 1.0")
    partial_credit: float = Field(ge=0.0, le=1.0, description="Partial progress credit")
    done: bool = Field(description="Whether the episode is complete")
    reason: str = Field(description="Human-readable explanation of the reward")

    class Config:
        json_schema_extra = {
            "example": {
                "score": 0.85,
                "partial_credit": 0.1,
                "done": False,
                "reason": "Query returned correct columns but wrong ordering"
            }
        }


class EnvironmentState(BaseModel):
    """Full environment state (returned by state() endpoint)."""
    current_task_id: str
    steps_taken: int
    max_steps: int
    episode_done: bool
    cumulative_reward: float
    last_observation: Optional[Observation] = None
    last_reward: Optional[Reward] = None
    db_initialized: bool = True
