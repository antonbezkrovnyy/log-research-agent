"""CLI client for the agent workflow.

Commands:
  python cli.py run "твоя задача"     — start workflow and interact (questions/answers in terminal)
  python cli.py attach --id ID        — continue interacting with a running workflow
  python cli.py start "твоя задача"   — start workflow, print id, exit
  python cli.py question --id ID      — print pending question, if any
  python cli.py answer --id ID TEXT   — signal a human answer
  python cli.py result --id ID        — wait for and print the final result
"""

import argparse
import asyncio
import uuid

from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter

from wf import ADDRESS, TASK_QUEUE, AgentWorkflow


async def connect() -> Client:
    return await Client.connect(ADDRESS, data_converter=pydantic_data_converter)


async def interactive(client: Client, workflow_id: str) -> None:
    handle = client.get_workflow_handle(workflow_id)
    result_task = asyncio.create_task(handle.result())
    try:
        while not result_task.done():
            try:
                q = await handle.query(AgentWorkflow.get_pending_question)
            except Exception:
                q = None
            if q:
                print(f"\nАГЕНТ СПРАШИВАЕТ: {q}")
                answer = input("ТВОЙ ОТВЕТ: ")
                await handle.signal(AgentWorkflow.human_answer, answer)
                print("(ответ отправлен)")
            await asyncio.sleep(1)
        print(f"\nРЕЗУЛЬТАТ: {result_task.result()}")
    except asyncio.CancelledError:
        result_task.cancel()
        print(f"\nотключён от {workflow_id} (workflow продолжает работать, attach --id {workflow_id})")


async def cmd_run(task: str) -> None:
    client = await connect()
    workflow_id = f"agent-{uuid.uuid4().hex[:8]}"
    await client.start_workflow(
        AgentWorkflow.run, args=(task, 12),
        id=workflow_id, task_queue=TASK_QUEUE,
    )
    print(f"workflow {workflow_id} запущен")
    await interactive(client, workflow_id)


async def cmd_attach(workflow_id: str) -> None:
    client = await connect()
    await interactive(client, workflow_id)


async def cmd_start(task: str) -> None:
    client = await connect()
    workflow_id = f"agent-{uuid.uuid4().hex[:8]}"
    await client.start_workflow(
        AgentWorkflow.run, args=(task, 12),
        id=workflow_id, task_queue=TASK_QUEUE,
    )
    print(workflow_id)


async def cmd_question(workflow_id: str) -> None:
    client = await connect()
    handle = client.get_workflow_handle(workflow_id)
    q = await handle.query(AgentWorkflow.get_pending_question)
    print(q if q else "(нет активного вопроса)")


async def cmd_answer(workflow_id: str, text: str) -> None:
    client = await connect()
    handle = client.get_workflow_handle(workflow_id)
    await handle.signal(AgentWorkflow.human_answer, text)
    print("ok")


async def cmd_result(workflow_id: str) -> None:
    client = await connect()
    handle = client.get_workflow_handle(workflow_id)
    print(await handle.result())


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run"); p.add_argument("task")
    p = sub.add_parser("attach"); p.add_argument("--id", required=True)
    p = sub.add_parser("start"); p.add_argument("task")
    p = sub.add_parser("question"); p.add_argument("--id", required=True)
    p = sub.add_parser("answer"); p.add_argument("--id", required=True); p.add_argument("text")
    p = sub.add_parser("result"); p.add_argument("--id", required=True)
    args = ap.parse_args()

    match args.cmd:
        case "run": asyncio.run(cmd_run(args.task))
        case "attach": asyncio.run(cmd_attach(args.id))
        case "start": asyncio.run(cmd_start(args.task))
        case "question": asyncio.run(cmd_question(args.id))
        case "answer": asyncio.run(cmd_answer(args.id, args.text))
        case "result": asyncio.run(cmd_result(args.id))


if __name__ == "__main__":
    main()
