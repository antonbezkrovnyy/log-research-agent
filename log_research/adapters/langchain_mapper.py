import json
import os
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any, TypedDict

from dotenv import load_dotenv
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import HumanMessage
from langchain_core.tools import tool
from langgraph.prebuilt import create_react_agent

from log_research.application.validate_mapping import MappingValidator
from log_research.domain import (
    FieldMapping,
    MappingContext,
    MappingIssue,
    MappingProposal,
    ParserRecord,
    TaxonomyField,
    UnmappedCapture,
)
from log_research.ports import (
    EventCategoryRegistry,
    SemanticTaxonomySearch,
    TaxonomyRegistry,
    TransformRegistry,
)

from .langchain_category_search import LangChainSemanticCategorySearch
from .langchain_parser import GatewayChatDeepSeek
from .langchain_taxonomy_search import LangChainSemanticTaxonomySearch
from .transforms import DeterministicTransformRegistry


_MAPPING_PROMPT = r"""Верни ровно один валидный JSON-объект MappingProposal без markdown.
Обязательные поля:
- taxonomy_version: строка версии из контекста;
- interpretation: выбранная модель события и нормализации;
- fields: список capture_key, taxonomy_key, value, rationale, transform_refs, evidence_observation_ids;
- unmapped: список capture_key, reason для каждого несопоставленного наблюдаемого capture;
- issues: список code, message, taxonomy_key; пустой список, если неопределённостей нет.
value=null означает capture; константа задаётся строкой value. capture_key может сопровождать константу как Evidence её происхождения, а для независимой константы быть пустой строкой.
transform_refs и evidence_observation_ids — списки строк. Используй только существующие transform names и Observation ids.
Коды issues: missing_context, missing_required_semantics, ambiguous_role, unsupported_transform, validation_failed.
"""


class _FieldResponse(TypedDict):
    capture_key: str
    taxonomy_key: str
    value: str | None
    rationale: str
    transform_refs: list[str]
    evidence_observation_ids: list[str]


class _UnmappedResponse(TypedDict):
    capture_key: str
    reason: str


class _IssueResponse(TypedDict):
    code: str
    message: str
    taxonomy_key: str | None


class _MappingResponse(TypedDict):
    fields: list[_FieldResponse]
    interpretation: str
    taxonomy_version: str
    unmapped: list[_UnmappedResponse]
    issues: list[_IssueResponse]


class LangChainMapper:
    def __init__(
        self,
        model: GatewayChatDeepSeek,
        taxonomy: TaxonomyRegistry,
        categories: EventCategoryRegistry,
        context: MappingContext,
        guidelines_path: str | Path = "docs/mp_siem_8_mapping_sequence.md",
        transforms: TransformRegistry | None = None,
        semantic_search: SemanticTaxonomySearch | None = None,
        category_search: LangChainSemanticCategorySearch | None = None,
        event_sink: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self._model = model
        self._taxonomy = taxonomy
        self._categories = categories
        self._context = context
        self._guidelines_path = Path(guidelines_path)
        self._transforms = transforms or DeterministicTransformRegistry()
        self._validator = MappingValidator(taxonomy, self._transforms, categories)
        self._semantic_search = semantic_search or LangChainSemanticTaxonomySearch(
            model,
            taxonomy,
        )
        self._category_search = category_search or LangChainSemanticCategorySearch(
            model,
            categories,
        )
        self._event_sink = event_sink

    @property
    def transforms(self) -> TransformRegistry:
        return self._transforms

    @property
    def validator(self) -> MappingValidator:
        return self._validator

    @classmethod
    def from_env(
        cls,
        taxonomy: TaxonomyRegistry,
        categories: EventCategoryRegistry,
        context: MappingContext,
        guidelines_path: str | Path = "docs/mp_siem_8_mapping_sequence.md",
        event_sink: Callable[[dict[str, Any]], None] | None = None,
    ) -> "LangChainMapper":
        load_dotenv(".env")
        model = GatewayChatDeepSeek(
            model=os.getenv("PARSER_AI_MODEL", "qwen3.8-flash-next-ru-noreason"),
            base_url=os.getenv("PARSER_AI_BASE_URL", "https://api.neuraldeep.ru/v1"),
            api_key=os.getenv("PARSER_AI_API_KEY"),
            temperature=0,
            timeout=60,
        )
        return cls(
            model,
            taxonomy,
            categories,
            context,
            guidelines_path=guidelines_path,
            event_sink=event_sink,
        )

    def propose(
        self,
        record: ParserRecord,
        *,
        feedback: str | None = None,
    ) -> MappingProposal:
        if record.semantic_profile is None:
            raise ValueError("parser record has no EventSemanticProfile")
        validation_called = False

        @tool
        def get_mapping_guidelines() -> str:
            """Возвращает общий порядок нормализации MP SIEM 8.0 и смысловые правила полей."""
            return self._guidelines_path.read_text(encoding="utf-8")

        @tool
        def list_required_fields() -> list[dict[str, Any]]:
            """Возвращает обязательные поля правила нормализации текущей версии таксономии."""
            return [
                _field_dict(field)
                for field in self._taxonomy.search("")
                if field.required and not field.automatic
            ]

        @tool
        def search_taxonomy_semantics(query: str) -> str:
            """Ищет поля и значения Enum по смыслу среди официальных описаний таксономии."""
            return json.dumps(
                [_field_dict(field) for field in self._semantic_search.search(query)],
                ensure_ascii=False,
            )

        @tool
        def get_taxonomy_field(key: str) -> dict[str, Any] | None:
            """Возвращает тип, обязательность, Auto-признак, описание и Enum поля."""
            field = self._taxonomy.get(key)
            return _field_dict(field) if field is not None and field.available else None

        @tool
        def search_event_categories(query: str) -> str:
            """Семантически ищет согласованные category.generic/high/low пути события."""
            return json.dumps(
                [path.to_dict() for path in self._category_search.search(query)],
                ensure_ascii=False,
            )

        @tool
        def get_normalization_context() -> dict[str, Any]:
            """Возвращает версию таксономии, namespace, transport, timezone и default_year."""
            return {
                "taxonomy_version": getattr(self._taxonomy, "version", "mp-siem@1"),
                **self._context.to_dict(),
            }

        @tool
        def list_transforms() -> list[dict[str, str]]:
            """Возвращает разрешённые детерминированные преобразования значений."""
            return [asdict(item) for item in self._transforms.list()]

        @tool
        def validate_mapping(proposal: dict[str, Any]) -> str:
            """Исполняет MappingProposal на всех Evidence и возвращает ошибки и normalized samples."""
            nonlocal validation_called
            validation_called = True
            try:
                candidate = _proposal_from_dict(proposal)
                outcome = self._validator.validate(record, candidate, self._context)
                return json.dumps(
                    {
                        "validation": asdict(outcome.validation),
                        "normalized_samples": [
                            asdict(item) for item in outcome.normalized_events
                        ],
                    },
                    ensure_ascii=False,
                )
            except (KeyError, TypeError, ValueError) as error:
                return json.dumps(
                    {
                        "validation": {
                            "valid": False,
                            "complete": False,
                            "errors": [{"code": "invalid_proposal", "message": str(error)}],
                        }
                    },
                    ensure_ascii=False,
                )

        agent = create_react_agent(
            self._model,
            tools=[
                get_mapping_guidelines,
                list_required_fields,
                search_taxonomy_semantics,
                get_taxonomy_field,
                search_event_categories,
                get_normalization_context,
                list_transforms,
                validate_mapping,
            ],
            prompt=(
                "Ты строишь MappingProposal нормализации Parser Family в MP SIEM. "
                "EventSemanticProfile — гипотеза, а не готовые action, subject, object или status. Переоцени их по правилам MP SIEM. "
                "Сначала вызови get_mapping_guidelines, list_required_fields и get_normalization_context. "
                "Определи action, object и status совместно: status относится к результату выбранного action, а не к судьбе соединения или другого объекта. "
                "После выбора действия определи subject как исполнителя действия. Отдельно различай event_src, src/dst, subject и object. "
                "Заполни category.* только одной согласованной ветвью через search_event_categories. "
                "Используй search_taxonomy_semantics по смыслу описаний полей и Enum, не по имени capture. "
                "Сформируй time, id и importance; не выдумывай отсутствующий контекст. Не заполняй automatic fields. "
                "Преобразования выбирай только из list_transforms. Не возвращай исполняемый код. "
                "Каждый наблюдаемый capture должен быть либо в fields, либо в unmapped с причиной. "
                "Если не хватает контекста или есть равнозначные роли, верни issues вместо догадки. "
                "Обязательно вызови validate_mapping на всём кандидате перед финальным ответом и исправь формальные ошибки. "
                "Ты не присваиваешь confirmed и не публикуешь результат. "
                + _MAPPING_PROMPT
            ),
            response_format=(_MAPPING_PROMPT, _MappingResponse),
        )

        payload = {
            "parser_id": record.parser_id,
            "semantic_profile": record.semantic_profile.to_dict(),
            "evidence": [
                {
                    "observation_id": item.observation_id,
                    "values": [
                        {"field_key": value.field_key, "lexeme": value.lexeme}
                        for value in item.execution.values
                    ],
                }
                for item in record.evidence[:3]
            ],
        }
        instructions = "Построй и проверь MappingProposal по переданному SemanticProfile и Evidence."
        if feedback:
            instructions += f"\nПрежняя попытка отклонена кодом:\n{feedback}"
        for attempt in range(3):
            validation_called = False
            structured_response = None
            attempt_instructions = instructions
            if attempt:
                attempt_instructions += "\nСформируй валидный RFC 8259 JSON без markdown."
            try:
                for event in agent.stream(
                    {
                        "messages": [
                            HumanMessage(
                                content=f"{attempt_instructions}\n"
                                + json.dumps(payload, ensure_ascii=False)
                            )
                        ]
                    },
                    config={"recursion_limit": 80},
                    stream_mode="updates",
                ):
                    if self._event_sink is not None:
                        self._event_sink(event)
                    for update in event.values():
                        if isinstance(update, dict) and "structured_response" in update:
                            structured_response = update["structured_response"]
                if structured_response is None:
                    raise RuntimeError("agent did not produce a structured response")
                if not validation_called:
                    raise OutputParserException("agent did not call validate_mapping")
                return _proposal_from_dict(structured_response)
            except (OutputParserException, json.JSONDecodeError, KeyError, TypeError):
                if attempt == 2:
                    raise
        raise RuntimeError("mapping retry loop exhausted")


def _proposal_from_dict(value: dict[str, Any]) -> MappingProposal:
    return MappingProposal(
        fields=tuple(
            FieldMapping(
                capture_key=item["capture_key"],
                taxonomy_key=item["taxonomy_key"],
                value=item.get("value"),
                rationale=item["rationale"],
                transform_refs=tuple(item.get("transform_refs", [])),
                evidence_observation_ids=tuple(
                    item.get("evidence_observation_ids", [])
                ),
            )
            for item in value["fields"]
        ),
        interpretation=value["interpretation"],
        taxonomy_version=value.get("taxonomy_version", ""),
        unmapped=tuple(UnmappedCapture(**item) for item in value.get("unmapped", [])),
        issues=tuple(MappingIssue(**item) for item in value.get("issues", [])),
    )


def _field_dict(field: TaxonomyField) -> dict[str, Any]:
    return {
        "key": field.key,
        "description": field.description,
        "data_type": field.data_type,
        "required": field.required,
        "automatic": field.automatic,
        "allowed_values": field.allowed_values,
        "allowed_value_descriptions": field.allowed_value_descriptions,
        "status": field.status,
        "decision": field.decision,
    }
