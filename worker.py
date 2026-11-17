"""Temporal worker: run once, keeps executing agent workflows."""

import asyncio

from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.worker import Worker

from wf import ADDRESS, TASK_QUEUE, AgentWorkflow
from activities import agent_step


async def main() -> None:
    client = await Client.connect(ADDRESS, data_converter=pydantic_data_converter)
    worker = Worker(
        client, task_queue=TASK_QUEUE,
        workflows=[AgentWorkflow], activities=[agent_step],
    )
    print(f"worker up, task queue {TASK_QUEUE!r}, Ctrl+C to stop")
    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
