import hashlib
import json
from dataclasses import asdict

from log_research.domain import (
    MappingContext,
    MappingProposal,
    MappingRecord,
    ParserRecord,
)
from log_research.ports import (
    EventCategoryRegistry,
    Mapper,
    MappingRegistry,
    TaxonomyRegistry,
    TransformRegistry,
)

from .validate_mapping import MappingValidator


class MapParser:
    def __init__(
        self,
        mapper: Mapper,
        taxonomy: TaxonomyRegistry,
        registry: MappingRegistry,
        transforms: TransformRegistry,
        categories: EventCategoryRegistry | None = None,
        context: MappingContext | None = None,
        validator: MappingValidator | None = None,
    ) -> None:
        self._mapper = mapper
        self._taxonomy = taxonomy
        self._registry = registry
        self._context = context or MappingContext()
        self._validator = validator or MappingValidator(taxonomy, transforms, categories)

    def execute(self, record: ParserRecord) -> MappingRecord:
        if record.semantic_profile is None:
            raise ValueError("cannot map parser without EventSemanticProfile")
        proposal = self._mapper.propose(record)
        outcome = self._validator.validate(record, proposal, self._context)
        for attempt in range(3):
            if outcome.validation.valid:
                break
            if attempt == 2:
                raise ValueError(
                    "mapping validation failed: "
                    + json.dumps(
                        [asdict(error) for error in outcome.validation.errors],
                        ensure_ascii=False,
                    )
                )
            proposal = self._mapper.propose(
                record,
                feedback=json.dumps(
                    [asdict(error) for error in outcome.validation.errors],
                    ensure_ascii=False,
                ),
            )
            outcome = self._validator.validate(record, proposal, self._context)

        if any(issue.code == "ambiguous_role" for issue in proposal.issues):
            status = "ambiguous"
        elif outcome.validation.complete:
            status = "candidate"
        else:
            status = "inconclusive"
        canonical = json.dumps(
            {
                "proposal": asdict(proposal),
                "semantic_profile": record.semantic_profile.to_dict(),
            },
            ensure_ascii=False,
            sort_keys=True,
        ).encode("utf-8")
        mapping = MappingRecord(
            mapping_id=f"sha256:{hashlib.sha256(canonical).hexdigest()}",
            parser_id=record.parser_id,
            family_id=record.family_id,
            dictionary=getattr(self._taxonomy, "version", "mp-siem@1"),
            fields=tuple(proposal.fields),
            status=status,
            interpretation=proposal.interpretation,
            evidence_observation_ids=tuple(
                item.observation_id for item in record.evidence
            ),
            semantic_profile=record.semantic_profile,
            unmapped=tuple(proposal.unmapped),
            issues=tuple(proposal.issues),
            validation=outcome.validation,
            normalized_samples=outcome.normalized_events,
        )
        return self._registry.register(mapping)
