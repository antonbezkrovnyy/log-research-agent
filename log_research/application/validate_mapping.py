import ipaddress
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from log_research.domain import (
    EventCategoryPath,
    MappingContext,
    MappingIssue,
    MappingProposal,
    MappingValidation,
    NormalizedEventPreview,
    ParserRecord,
    TaxonomyField,
)
from log_research.ports import EventCategoryRegistry, TaxonomyRegistry, TransformRegistry


@dataclass(frozen=True, slots=True)
class ValidatedMapping:
    validation: MappingValidation
    normalized_events: tuple[NormalizedEventPreview, ...]


class MappingValidator:
    def __init__(
        self,
        taxonomy: TaxonomyRegistry,
        transforms: TransformRegistry,
        categories: EventCategoryRegistry | None = None,
    ) -> None:
        self._taxonomy = taxonomy
        self._transforms = transforms
        self._categories = categories

    def validate(
        self,
        record: ParserRecord,
        proposal: MappingProposal,
        context: MappingContext,
    ) -> ValidatedMapping:
        errors = []
        taxonomy_version = getattr(self._taxonomy, "version", "mp-siem@1")
        if proposal.taxonomy_version != taxonomy_version:
            errors.append(
                MappingIssue(
                    "taxonomy_version_mismatch",
                    f"expected {taxonomy_version}, got {proposal.taxonomy_version}",
                )
            )

        taxonomy_keys = [mapping.taxonomy_key for mapping in proposal.fields]
        if len(taxonomy_keys) != len(set(taxonomy_keys)):
            errors.append(MappingIssue("duplicate_taxonomy_field", "taxonomy keys must be unique"))

        required = {
            field.key for field in self._taxonomy.search("")
            if field.required and not field.automatic
        }
        missing_required = required - set(taxonomy_keys)
        for key in sorted(missing_required):
            errors.append(MappingIssue("missing_required", f"required field is absent: {key}", key))

        observed = {
            value.field_key: value.lexeme
            for evidence in record.evidence
            for value in evidence.execution.values
        }
        described = (
            {field.capture_key for field in record.semantic_profile.fields}
            if record.semantic_profile is not None
            else set(observed)
        )
        known_observations = {item.observation_id for item in record.evidence}
        transform_names = {item.name for item in self._transforms.list()}
        for mapping in proposal.fields:
            taxonomy = self._taxonomy.get(mapping.taxonomy_key)
            if taxonomy is None or not taxonomy.available:
                errors.append(
                    MappingIssue(
                        "unknown_taxonomy_field",
                        f"unknown or unavailable field: {mapping.taxonomy_key}",
                        mapping.taxonomy_key,
                    )
                )
                continue
            if taxonomy.automatic:
                errors.append(
                    MappingIssue(
                        "automatic_field",
                        f"automatic field must not be mapped: {mapping.taxonomy_key}",
                        mapping.taxonomy_key,
                    )
                )
            if mapping.capture_key and mapping.capture_key not in described:
                errors.append(
                    MappingIssue(
                        "unknown_semantic_capture",
                        f"capture lacks semantic profile: {mapping.capture_key}",
                        mapping.taxonomy_key,
                    )
                )
            if mapping.value is None and mapping.capture_key not in observed:
                errors.append(
                    MappingIssue(
                        "unknown_capture",
                        f"capture has no Evidence values: {mapping.capture_key}",
                        mapping.taxonomy_key,
                    )
                )
            if mapping.value is None and not mapping.capture_key:
                errors.append(
                    MappingIssue(
                        "missing_source",
                        f"mapping needs capture or constant: {mapping.taxonomy_key}",
                        mapping.taxonomy_key,
                    )
                )
            if len(mapping.rationale.strip()) < 10:
                errors.append(
                    MappingIssue(
                        "missing_rationale",
                        f"rationale is required: {mapping.taxonomy_key}",
                        mapping.taxonomy_key,
                    )
                )
            unknown_transforms = set(mapping.transform_refs) - transform_names
            for name in sorted(unknown_transforms):
                errors.append(
                    MappingIssue(
                        "unknown_transform",
                        f"unknown transform {name} for {mapping.taxonomy_key}",
                        mapping.taxonomy_key,
                    )
                )
            unknown_evidence = set(mapping.evidence_observation_ids) - known_observations
            if unknown_evidence:
                errors.append(
                    MappingIssue(
                        "unknown_evidence",
                        f"unknown Observation references: {sorted(unknown_evidence)}",
                        mapping.taxonomy_key,
                    )
                )

        unmapped_keys = [item.capture_key for item in proposal.unmapped]
        if len(unmapped_keys) != len(set(unmapped_keys)):
            errors.append(MappingIssue("duplicate_unmapped", "unmapped captures must be unique"))
        for key in unmapped_keys:
            if key not in observed:
                errors.append(MappingIssue("unknown_unmapped", f"unknown capture: {key}"))
        accounted = {mapping.capture_key for mapping in proposal.fields if mapping.capture_key}
        accounted.update(unmapped_keys)
        for key in sorted(set(observed) - accounted):
            errors.append(MappingIssue("unaccounted_capture", f"capture is neither mapped nor unmapped: {key}"))

        normalized = []
        evidence_succeeded = 0
        for evidence in record.evidence:
            values = {
                value.field_key: value.lexeme for value in evidence.execution.values
            }
            event = {}
            event_errors = []
            for mapping in proposal.fields:
                taxonomy = self._taxonomy.get(mapping.taxonomy_key)
                if taxonomy is None:
                    continue
                if mapping.value is not None:
                    value: Any = mapping.value
                elif mapping.capture_key in values:
                    value = values[mapping.capture_key]
                else:
                    continue
                try:
                    for transform in mapping.transform_refs:
                        value = self._transforms.apply(transform, value, context)
                    _validate_type(taxonomy, value)
                    _validate_special_field(mapping.taxonomy_key, value, context)
                except (TypeError, ValueError) as error:
                    event_errors.append(str(error))
                    continue
                event[mapping.taxonomy_key] = value
            event_errors.extend(self._validate_category_event(event))
            if event_errors:
                errors.append(
                    MappingIssue(
                        "evidence_validation",
                        f"{evidence.observation_id}: " + "; ".join(event_errors[:8]),
                    )
                )
            else:
                evidence_succeeded += 1
                if len(normalized) < 3:
                    normalized.append(
                        NormalizedEventPreview(evidence.observation_id, event)
                    )

        if not record.evidence:
            errors.append(MappingIssue("empty_evidence", "mapping requires Parser Evidence"))
        if "id" in taxonomy_keys and (context.namespace is None or context.transport is None):
            errors.append(
                MappingIssue(
                    "missing_context",
                    "namespace and transport are required to validate id",
                    "id",
                )
            )
        incomplete_codes = {"missing_required", "missing_context"}
        valid = not any(error.code not in incomplete_codes for error in errors)
        complete = (
            valid
            and not errors
            and not proposal.issues
            and evidence_succeeded == len(record.evidence)
        )
        validation = MappingValidation(
            valid=valid,
            complete=complete,
            evidence_total=len(record.evidence),
            evidence_succeeded=evidence_succeeded,
            errors=tuple(errors),
        )
        return ValidatedMapping(validation, tuple(normalized))

    def _validate_category_event(self, event: dict[str, Any]) -> list[str]:
        keys = ("category.generic", "category.high", "category.low")
        present = [key for key in keys if key in event]
        if not present:
            return []
        if present != list(keys[: len(present)]):
            return ["category.generic/high/low must form a prefix without gaps"]
        if "category.high" not in event:
            return ["category.high is required when event categorization is used"]
        if self._categories is None:
            return []
        path = EventCategoryPath(
            generic=event["category.generic"],
            high=event["category.high"],
            low=event.get("category.low"),
        )
        if not self._categories.validate(path):
            return [f"invalid MP SIEM category path: {path}"]
        return []


def _validate_type(field: TaxonomyField, value: Any) -> None:
    data_type = field.data_type
    if data_type == "Enum":
        if not isinstance(value, str) or value not in field.allowed_values:
            raise ValueError(f"value {value!r} is not allowed for {field.key}")
        return
    if data_type == "String":
        if not isinstance(value, str):
            raise ValueError(f"{field.key} requires String")
    elif data_type == "Number":
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError(f"{field.key} requires integer Number")
    elif data_type == "Bool":
        if not isinstance(value, bool):
            raise ValueError(f"{field.key} requires Bool")
    elif data_type == "IPAddress":
        ipaddress.ip_address(str(value))
    elif data_type == "Network":
        ipaddress.ip_network(str(value))
    elif data_type == "MACAddress":
        if re.fullmatch(r"[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}", str(value)) is None:
            raise ValueError(f"{field.key} requires MACAddress")
    elif data_type == "DateTime":
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
            raise ValueError(f"{field.key} requires DateTime in UTC")
    elif data_type == "UUID":
        uuid.UUID(str(value))
    elif data_type == "StringList":
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise ValueError(f"{field.key} requires StringList")
    elif data_type == "UUIDList":
        if not isinstance(value, list):
            raise ValueError(f"{field.key} requires UUIDList")
        for item in value:
            uuid.UUID(str(item))


def _validate_special_field(key: str, value: Any, context: MappingContext) -> None:
    if key in ("event_src.vendor", "event_src.title"):
        if not isinstance(value, str) or value != value.lower() or any(
            character.isspace() for character in value
        ):
            raise ValueError(f"{key} must be lowercase without whitespace")
    if key == "id":
        if context.namespace is None or context.transport is None:
            return
        parts = str(value).split("_", 4)
        if len(parts) != 5 or not all(parts):
            raise ValueError("id must contain namespace_vendor_title_transport_type")
        if parts[0] != context.namespace or parts[3] != context.transport:
            raise ValueError("id namespace or transport differs from MappingContext")
