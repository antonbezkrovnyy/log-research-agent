"""LangChain LLM step (activity). No workflow code may import this module."""

import os

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from temporalio import activity

from schemas import AgentStep

STEP_SYSTEM = """You are an agent working on the human's task, step by step.

Decide your next step:
- action="ask_human": the task is underspecified or you need a decision only the human can make (missing input, ambiguous goal, a choice between approaches). Ask ONE precise question. Use sparingly — at most one or two questions per task.
- action="final": you have everything needed. Give the full answer in "answer".

Be concrete. Never invent facts you asked about but were not given."""


def make_model() -> ChatOpenAI:
    load_dotenv()
    return ChatOpenAI(
        model=os.getenv("PARSER_AI_MODEL", "qwen3.8-flash-next-ru-noreason"),
        base_url=os.getenv("PARSER_AI_BASE_URL", "https://api.neuraldeep.ru/v1"),
        api_key=os.getenv("PARSER_AI_API_KEY"),
        temperature=0,
        max_tokens=8_192,
    )


@activity.defn
async def agent_step(messages: list[dict]) -> AgentStep:
    model = make_model().with_structured_output(AgentStep)
    lc_messages = []
    for m in messages:
        if m["role"] == "system":
            lc_messages.append(SystemMessage(content=m["content"]))
        elif m["role"] == "assistant":
            lc_messages.append(AIMessage(content=m["content"]))
        else:
            lc_messages.append(HumanMessage(content=m["content"]))
    return model.invoke(lc_messages)
