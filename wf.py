"""Workflow: целиком делегирует задачу activity "run_agent".

Цикл агента (ReAct, вызовы инструментов) крутится внутри одной activity,
поэтому workflow пустой — просто надёжный вызов с таймаутом и ретраями.
"""

import os
from datetime import timedelta

from temporalio import workflow

TASK_QUEUE = "agent-queue"
ADDRESS = os.getenv("TEMPORAL_ADDRESS", "127.0.0.1:17233")


@workflow.defn
class AgentWorkflow:
    @workflow.run
    async def run(self, task: str) -> str:
        return await workflow.execute_activity(
            "run_agent", task,
            start_to_close_timeout=timedelta(minutes=10),
        )
