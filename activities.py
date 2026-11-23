"""Activity: весь агент (LangGraph create_react_agent) крутится здесь.

Workflow этот файл импортировать не может (Temporal запрещает тяжёлые
зависимости в коде workflow), поэтому цикл агента живёт в одной activity.

Плюс: готовый ReAct-цикл и вызов инструментов из коробки, никаких схем.
Минус: durable-переживаемость на уровне целого прогона — если воркер упадёт
посреди задачи, activity перезапустится с начала. Для игрушки — нормально.
"""

import os

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent
from temporalio import activity


@tool
def calculator(expression: str) -> str:
    """Вычисляет арифметическое выражение. Примеры: "17*23", "(2+3)/4"."""
    try:
        # ВНИМАНИЕ: eval выполнит любой код. Для игрушки сойдёт, в проде — нет.
        return str(eval(expression))
    except Exception as e:
        return f"Ошибка вычисления: {e}"


def make_model() -> ChatOpenAI:
    """Модель из настроек .env (имена переменных — исторические, не трогал)."""
    load_dotenv()
    return ChatOpenAI(
        model=os.getenv("PARSER_AI_MODEL", "qwen3.8-flash-next-ru-noreason"),
        base_url=os.getenv("PARSER_AI_BASE_URL", "https://api.neuraldeep.ru/v1"),
        api_key=os.getenv("PARSER_AI_API_KEY"),
        temperature=0,
    )


@activity.defn
async def run_agent(task: str) -> str:
    """Один прогон агента: задача текстом -> ответ текстом."""
    agent = create_react_agent(make_model(), tools=[calculator])
    result = await agent.ainvoke({"messages": [HumanMessage(content=task)]})
    return result["messages"][-1].content
