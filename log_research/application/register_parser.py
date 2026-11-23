import hashlib
import json

from log_research.domain import (
    EventSemanticProfile,
    Observation,
    ParserEvidence,
    ParserExecution,
    ParserProposal,
    ParserRecord,
    ParserSpec,
)
from log_research.ports import ObservationResolver, ParserRegistry

from .execute_parser import ExecuteParser
from .extraction_quality import assess_extraction, requires_semantic_description
from .structural_skeleton import build_structural_skeleton


class RegisterParser:
    def __init__(
        self,
        registry: ParserRegistry,
        execute_parser: ExecuteParser | None = None,
        observation_resolver: ObservationResolver | None = None,
    ) -> None:
        self._registry = registry
        self._execute_parser = execute_parser
        self._observation_resolver = observation_resolver

    def execute(
        self,
        proposal: ParserProposal,
        observation: Observation,
        execution: ParserExecution,
    ) -> ParserRecord:
        return self.execute_many(proposal, ((observation, execution),))

    def execute_many(
        self,
        proposal: ParserProposal,
        observations_executions: tuple[tuple[Observation, ParserExecution], ...],
    ) -> ParserRecord:
        if not observations_executions:
            raise ValueError("cannot register ParserSpec without Evidence")
        if any(not _has_full_coverage(execution) for _, execution in observations_executions):
            raise ValueError("only matched ParserSpec with full coverage can be registered")
        for observation, execution in observations_executions:
            quality = assess_extraction(observation, proposal.parser, execution)
            if not quality.complete:
                raise ValueError(quality.issues[0].message)

        canonical = json.dumps(
            proposal.parser.to_dict(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        parser_id = f"sha256:{hashlib.sha256(canonical).hexdigest()}"

        evidence: dict[str, ParserEvidence] = {}
        family_id = parser_id
        revision = 1
        if proposal.based_on is not None:
            previous = self._registry.get(proposal.based_on)
            if previous is None:
                raise ValueError(f"base parser not found: {proposal.based_on}")
            if self._execute_parser is None or self._observation_resolver is None:
                raise ValueError("regression requires ExecuteParser and ObservationResolver")
            family_id = previous.family_id or previous.parser_id
            revision = previous.revision + 1
            for previous_evidence in previous.evidence:
                previous_observation = self._observation_resolver.resolve(
                    previous_evidence.raw_ref,
                    dataset_id=previous_evidence.dataset_id,
                )
                regression = self._execute_parser.execute(
                    previous_observation,
                    proposal.parser,
                )
                if not _has_full_coverage(regression):
                    raise ValueError(
                        "parser extension breaks previous Observation: "
                        + previous_observation.observation_id
                    )
                evidence[previous_observation.observation_id] = ParserEvidence(
                    observation_id=previous_observation.observation_id,
                    dataset_id=previous_observation.dataset_id,
                    raw_ref=previous_observation.raw_ref,
                    execution=regression,
                )

        for observation, execution in observations_executions:
            evidence[observation.observation_id] = ParserEvidence(
                observation_id=observation.observation_id,
                dataset_id=observation.dataset_id,
                raw_ref=observation.raw_ref,
                execution=execution,
            )

        if proposal.semantic_profile is not None:
            validation_evidence = list(evidence.values())
            existing = self._registry.get(parser_id)
            if existing is not None:
                validation_evidence.extend(existing.evidence)
            _validate_semantic_profile(
                proposal.semantic_profile,
                tuple(item.execution for item in validation_evidence),
                proposal.parser,
            )

        record = ParserRecord(
            parser_id=parser_id,
            version=1,
            spec=proposal.parser,
            parser_description=proposal.parser_description,
            interpretation=proposal.interpretation,
            evidence=tuple(evidence.values()),
            semantic_profile=proposal.semantic_profile,
            skeleton_digest=build_structural_skeleton(
                observations_executions[0][0],
                proposal.parser,
                observations_executions[0][1],
            ).digest,
            based_on=proposal.based_on,
            family_id=family_id,
            revision=revision,
        )
        return self._registry.register_many([record])[0]


def _validate_semantic_profile(
    profile: EventSemanticProfile,
    executions: tuple[ParserExecution, ...],
    parser: ParserSpec,
) -> None:
    lexemes: dict[str, set[str]] = {}
    for execution in executions:
        for value in execution.values:
            if requires_semantic_description(parser, value.field_key):
                lexemes.setdefault(value.field_key, set()).add(value.lexeme)
    described = {field.capture_key for field in profile.fields}
    missing = set(lexemes) - described
    if missing:
        raise ValueError(
            "semantic profile lacks observed captures: " + ", ".join(sorted(missing))
        )
    for field in profile.fields:
        observed = lexemes.get(field.capture_key, set())
        if any(example not in observed for example in field.examples):
            raise ValueError(
                f"semantic examples for {field.capture_key} do not occur in Evidence"
            )


def _has_full_coverage(execution: ParserExecution) -> bool:
    coverage = execution.captured_coverage
    return (
        execution.outcome == "matched"
        and coverage is not None
        and coverage.full_coverage
    )
