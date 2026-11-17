"""Temporal workflow with a LangChain agent step and human interrupts.

The loop lives in the workflow (durable). Each LLM call is an activity.
When the model chooses action="ask_human", the workflow publishes the
question and blocks on workflow.wait_condition until the CLI signals an answer.
"""

import os
from datetime import timedelta

from temporalio import workflow

from schemas import AgentStep

TASK_QUEUE = "agent-cli"
ADDRESS = os.getenv("TEMPORAL_ADDRESS", "127.0.0.1:17233")


@workflow.defn
class AgentWorkflow:
    def __init__(self) -> None:
        self.messages: list[dict] = []
        self.pending_question: str | None = None
        self._answer: str | None = None
        self.steps = 0

    @workflow.signal
    def human_answer(self, answer: str) -> None:
        self._answer = answer

    @workflow.query
    def get_pending_question(self) -> str | None:
        return self.pending_question

    @workflow.query
    def get_steps(self) -> int:
        return self.steps

    @workflow.run
    async def run(self, task: str, max_steps: int = 10) -> str:
        self.messages = [
            {"role": "system", "content": STEP_SYSTEM_TEXT},
            {"role": "user", "content": task},
        ]
        for _ in range(max_steps):
            self.steps += 1
            raw = await workflow.execute_activity(
                "agent_step", self.messages,
                start_to_close_timeout=timedelta(seconds=180),
            )
            step = AgentStep(**raw)
            self.messages.append({
                "role": "assistant",
                "content": (
                    f"reasoning: {step.reasoning}\naction: {step.action}"
                    + (f"\nquestion: {step.question}" if step.question else "")
                    + (f"\nanswer: {step.answer}" if step.answer else "")
                ),
            })
            if step.action == "final":
                return step.answer or ""
            self.pending_question = step.question or ""
            await workflow.wait_condition(lambda: self._answer is not None)
            self.messages.append({"role": "user", "content": f"Human answer: {self._answer}"})
            self._answer = None
            self.pending_question = None
        return "Stopped: max_steps reached without a final answer."


STEP_SYSTEM_TEXT = """You are an agent working on the human's task, step by step.

Decide your next step:
- action="ask_human": the task is underspecified or you need a decision only the human can make (missing input, ambiguous goal, a choice between approaches). Ask ONE precise question. Use sparingly — at most one or two questions per task.
- action="final": you have everything needed. Give the full answer in "answer".

Be concrete. Never invent facts you asked about but were not given."""
