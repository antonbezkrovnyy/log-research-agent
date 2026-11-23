"""Запуск агента: воркер и клиент в одном процессе.

    uv run python run.py "твоя задача"

Worker поднимается прямо здесь (async with Worker ...) и обслуживает
запущенный workflow, поэтому отдельный worker.py не нужен.
Предполагается, что Temporal dev-server уже работает:
    tools/temporal.exe server start-dev --port 17233
"""

import asyncio
import sys

from temporalio.client import Client
from temporalio.worker import Worker

from activities import run_agent
from wf import ADDRESS, TASK_QUEUE, AgentWorkflow


async def main() -> None:
    task = " ".join(sys.argv[1:]) or "Сколько будет 17*23+5?"
    client = await Client.connect(ADDRESS)
    async with Worker(
        client,
        task_queue=TASK_QUEUE,
        workflows=[AgentWorkflow],
        activities=[run_agent],
    ):
        result = await client.execute_workflow(
            AgentWorkflow.run, task,
            id="agent-run", task_queue=TASK_QUEUE,
        )
    print(f"\nОТВЕТ АГЕНТА:\n{result}")


if __name__ == "__main__":
    asyncio.run(main())
