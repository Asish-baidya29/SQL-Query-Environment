"""
SQL Query Environment — Core Logic.

Manages SQLite database state, episode flow, and reward computation.
"""

import sqlite3
import time
import threading
from typing import Optional, Tuple
from env.models import Action, Observation, Reward, EnvironmentState, QueryResult
from tasks.task_definitions import (
    TASKS, GRADERS, SCHEMA_SQL, SCHEMA_INFO, SEED_SQL, _run_query
)


MAX_STEPS = 10
HINT_AFTER_STEPS = 5


class SQLQueryEnvironment:
    """
    OpenEnv-compatible SQL Query Environment.

    An agent receives a natural-language SQL task and must write correct SQL queries
    against a shared SQLite e-commerce database. The environment tracks progress,
    provides partial rewards, and terminates when the task is solved or steps exhausted.
    """

    def __init__(self, task_id: str = "easy"):
        self._lock = threading.Lock()
        self._task_id = task_id
        self._conn: Optional[sqlite3.Connection] = None
        self._steps_taken = 0
        self._cumulative_reward = 0.0
        self._episode_done = False
        self._last_observation: Optional[Observation] = None
        self._last_reward: Optional[Reward] = None
        self._best_score = 0.0

        self._init_db()

    def _init_db(self):
        """Initialize an in-memory SQLite database with schema and seed data."""
        self._conn = sqlite3.connect(":memory:", check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA_SQL)
        self._conn.executescript(SEED_SQL)
        self._conn.commit()

    def reset(self, task_id: Optional[str] = None) -> Observation:
        """Reset the environment to a clean state for the given task."""
        with self._lock:
            if task_id:
                self._task_id = task_id

            # Reinitialize DB to guarantee clean state
            if self._conn:
                self._conn.close()
            self._init_db()

            self._steps_taken = 0
            self._cumulative_reward = 0.0
            self._episode_done = False
            self._best_score = 0.0
            self._last_reward = None

            task = TASKS[self._task_id]
            obs = Observation(
                task_id=self._task_id,
                task_description=task.description,
                schema_info=SCHEMA_INFO,
                query_result=None,
                error_message=None,
                steps_taken=0,
                max_steps=MAX_STEPS,
                last_action_type=None,
                hint=None,
            )
            self._last_observation = obs
            return obs

    def step(self, action: Action) -> Tuple[Observation, Reward, bool, dict]:
        """
        Execute one step in the environment.

        Args:
            action: Agent's Action (sql_query + action_type)

        Returns:
            (observation, reward, done, info)
        """
        with self._lock:
            if self._episode_done:
                # Return terminal state
                return self._last_observation, Reward(
                    score=0.0, partial_credit=0.0, done=True,
                    reason="Episode already done. Call reset() to start a new episode."
                ), True, {}

            self._steps_taken += 1

            task = TASKS[self._task_id]
            query_result = None
            error_message = None
            score = 0.0
            partial_credit = 0.0

            # Handle action types
            if action.action_type == "reset_task":
                return self.reset(self._task_id), Reward(
                    score=0.0, partial_credit=0.0, done=False,
                    reason="Task reset by agent."
                ), False, {}

            elif action.action_type in ("execute", "explain"):
                sql = action.sql_query.strip()

                if not sql:
                    error_message = "Empty query submitted."
                    reason = "Empty query — no score."
                else:
                    # Safety: block destructive statements
                    sql_upper = sql.upper()
                    forbidden = ("DROP ", "DELETE ", "UPDATE ", "INSERT ", "ALTER ", "TRUNCATE ")
                    if any(sql_upper.startswith(kw) or f" {kw}" in sql_upper for kw in forbidden):
                        error_message = "Destructive SQL statement not allowed in this environment."
                        reason = "Destructive statement blocked."
                        score = 0.0
                    else:
                        # Execute and grade
                        result, error, exec_ms = _run_query(self._conn, sql)
                        if error:
                            error_message = error
                            # Small partial credit if query has right structure but syntax error
                            has_select = 'select' in sql.lower()
                            has_from = 'from' in sql.lower()
                            partial_credit = 0.05 if (has_select and has_from) else 0.0
                            reason = f"SQL error: {error}"
                        else:
                            cols, rows = result
                            query_result = QueryResult(
                                columns=list(cols),
                                rows=[list(r) for r in rows],
                                row_count=len(rows),
                                execution_time_ms=round(exec_ms, 2),
                            )

                            # Grade the query
                            grader = GRADERS[self._task_id]
                            score, reason = grader.grade(self._conn, sql)

                            # Track best score for partial credit shaping
                            if score > self._best_score:
                                self._best_score = score
                            partial_credit = max(0.0, score - self._best_score + 0.01)

            # Determine done conditions
            done = False
            if score >= 1.0:
                done = True
                reason = "Task solved! " + reason
            elif self._steps_taken >= MAX_STEPS:
                done = True
                reason = f"Max steps ({MAX_STEPS}) reached. Best score: {self._best_score:.3f}. " + reason

            self._episode_done = done

            # Step reward = current score - previous best (progress signal)
            step_reward = max(0.0, score - (self._cumulative_reward / max(self._steps_taken - 1, 1)))
            self._cumulative_reward += score

            # Provide hint after HINT_AFTER_STEPS
            hint = None
            if self._steps_taken >= HINT_AFTER_STEPS and score < 0.5:
                hint = task.hint

            obs = Observation(
                task_id=self._task_id,
                task_description=task.description,
                schema_info=SCHEMA_INFO,
                query_result=query_result,
                error_message=error_message,
                steps_taken=self._steps_taken,
                max_steps=MAX_STEPS,
                last_action_type=action.action_type,
                hint=hint,
            )
            self._last_observation = obs

            reward = Reward(
                score=score,
                partial_credit=partial_credit,
                done=done,
                reason=reason,
            )
            self._last_reward = reward

            info = {
                "best_score": self._best_score,
                "step_reward": round(step_reward, 4),
                "steps_remaining": MAX_STEPS - self._steps_taken,
            }

            return obs, reward, done, info

    def state(self) -> EnvironmentState:
        """Return full current environment state."""
        with self._lock:
            return EnvironmentState(
                current_task_id=self._task_id,
                steps_taken=self._steps_taken,
                max_steps=MAX_STEPS,
                episode_done=self._episode_done,
                cumulative_reward=round(self._cumulative_reward, 4),
                last_observation=self._last_observation,
                last_reward=self._last_reward,
                db_initialized=self._conn is not None,
            )
