import hashlib
import json
from dataclasses import replace

from log_research.domain import (
    FateCounts,
    Observation,
    ParserExecution,
    ParserProposal,
    ParserSpec,
    PopulationExecution,
    RecordDisposition,
    ResearchResult,
    ResearchStep,
)
from log_research.ports import FamilyParserProposer, ObservationResolver, ParserRegistry

from .execute_population import ExecuteParserOnPopulation
from .extraction_quality import assess_extraction
from .structural_skeleton import build_structural_skeleton
from .family_policy import (
    payload_anchor,
    validate_no_top_level_payload_alternatives,
    validate_population_coherence,
)
from .register_parser import RegisterParser


class AmbiguousExistingParsers(Exception):
    def __init__(self, populations) -> None:
        self.populations = populations


class AttemptIndex:
    def __init__(self) -> None:
        self._counts: dict[str, int] = {}

    def reject(self, parser: ParserSpec, residual: tuple[Observation, ...], policy: str) -> int:
        canonical = json.dumps(parser.to_dict(), sort_keys=True, separators=(",", ":"))
        scope = ",".join(item.observation_id for item in residual)
        key = hashlib.sha256(f"{policy}\0{canonical}\0{scope}".encode()).hexdigest()
        self._counts[key] = self._counts.get(key, 0) + 1
        return self._counts[key]


class ResearchPopulation:
    def __init__(
        self,
        proposer: FamilyParserProposer,
        execute_population: ExecuteParserOnPopulation,
        parser_registry: ParserRegistry,
        register_parser: RegisterParser,
        observation_resolver: ObservationResolver | None = None,
        *,
        family_mode: str = "code",
        max_rounds: int = 12,
        policy_version: str = "family-v1",
    ) -> None:
        self._proposer = proposer
        self._execute_population = execute_population
        self._parser_registry = parser_registry
        self._register_parser = register_parser
        self._observation_resolver = observation_resolver
        self._family_mode = family_mode
        self._max_rounds = max_rounds
        self._policy_version = policy_version

    def execute(self, observations: tuple[Observation, ...]) -> ResearchResult:
        if not observations:
            return ResearchResult((), FateCounts(), ())

        residual = tuple(observations)
        final: dict[str, RecordDisposition] = {}
        steps = []
        attempts = AttemptIndex()
        extension_rejections = 0
        feedback = None
        force_new_root = False
        last_execution = None
        invalid_parser_ids = set()

        for _ in range(self._max_rounds):
            if not residual:
                break

            scope = residual
            if self._family_mode == "hybrid":
                anchor = payload_anchor(residual[0].raw.text or "")
                scope = tuple(
                    item
                    for item in residual
                    if payload_anchor(item.raw.text or "") == anchor
                )

            try:
                reuse = self._best_existing(scope, invalid_parser_ids)
            except AmbiguousExistingParsers as conflict:
                population = _ambiguous_population(conflict.populations)
                for item in population.dispositions:
                    final[item.observation.observation_id] = item
                ambiguous_ids = {
                    item.observation.observation_id for item in population.dispositions
                }
                residual = tuple(
                    item for item in residual
                    if item.observation_id not in ambiguous_ids
                )
                steps.append(
                    ResearchStep(
                        action="rejected",
                        parser=population.parser,
                        execution=population,
                        reason_code="ambiguous_existing_parsers",
                    )
                )
                last_execution = population
                continue
            if reuse is not None:
                record, population = reuse
                try:
                    self._register_existing(record, population)
                except ValueError as error:
                    invalid_parser_ids.add(record.parser_id)
                    steps.append(
                        ResearchStep(
                            action="rejected",
                            parser=population.parser,
                            execution=population,
                            parser_id=record.parser_id,
                            family_id=record.family_id,
                            reason_code=str(error),
                        )
                    )
                    last_execution = population
                    continue
                action = "reuse"
                parser_id = record.parser_id
                family_id = record.family_id
            else:
                proposal = self._proposer.propose_family(
                    scope[:5],
                    feedback=feedback,
                    force_new_root=force_new_root,
                )
                population = self._execute_population.execute(
                    scope,
                    proposal.parser,
                )
                record = None
                parser_id = None
                family_id = None
                action = "extend" if proposal.based_on else "new_root"

            if population.fate_counts.covered == 0:
                rejection_count = attempts.reject(
                    population.parser,
                    scope,
                    self._policy_version,
                )
                if record is None and proposal.based_on is not None:
                    extension_rejections += 1
                force_new_root = extension_rejections >= 2 or rejection_count >= 2
                feedback = _feedback(population, "no_new_coverage")
                steps.append(
                    ResearchStep(
                        action="rejected",
                        parser=population.parser,
                        execution=population,
                        reason_code="no_new_coverage",
                    )
                )
                last_execution = population
                continue

            if record is None:
                try:
                    record = self._register_new(proposal, population)
                except ValueError as error:
                    extension_rejections += 1 if proposal.based_on else 0
                    rejection_count = attempts.reject(
                        proposal.parser,
                        scope,
                        self._policy_version,
                    )
                    force_new_root = extension_rejections >= 2 or rejection_count >= 2
                    feedback = str(error)
                    steps.append(
                        ResearchStep(
                            action="rejected",
                            parser=proposal.parser,
                            execution=population,
                            reason_code=str(error),
                        )
                    )
                    last_execution = population
                    continue
                parser_id = record.parser_id
                family_id = record.family_id
                action = "extend" if record.based_on else action

            covered = {
                item.observation.observation_id: replace(item, parser_id=parser_id)
                for item in population.dispositions
                if item.fate == "covered"
            }
            final.update(covered)
            covered_ids = set(covered)
            residual = tuple(
                item for item in residual if item.observation_id not in covered_ids
            )
            steps.append(
                ResearchStep(
                    action=action,
                    parser=population.parser,
                    execution=population,
                    parser_id=parser_id,
                    family_id=family_id,
                )
            )
            extension_rejections = 0
            feedback = None
            force_new_root = False
            last_execution = population

        if residual:
            if last_execution is not None:
                remaining = {
                    item.observation.observation_id: item
                    for item in last_execution.dispositions
                }
                for observation in residual:
                    previous = remaining.get(observation.observation_id)
                    if previous is not None and previous.fate == "error":
                        final[observation.observation_id] = previous
                    else:
                        final[observation.observation_id] = _unknown(observation)
            else:
                for observation in residual:
                    final[observation.observation_id] = _unknown(observation)

        ordered = tuple(final[item.observation_id] for item in observations)
        counts = FateCounts(
            covered=sum(item.fate == "covered" for item in ordered),
            unknown=sum(item.fate == "unknown" for item in ordered),
            ambiguous=sum(item.fate == "ambiguous" for item in ordered),
            error=sum(item.fate == "error" for item in ordered),
        )
        return ResearchResult(ordered, counts, tuple(steps))

    def _best_existing(
        self,
        residual: tuple[Observation, ...],
        skip_parser_ids: set[str],
    ) -> tuple[object, PopulationExecution] | None:
        latest = {}
        for record in self._parser_registry.search(""):
            family = record.family_id or record.parser_id
            latest[family] = max(latest.get(family, 0), record.revision)
        candidates = []
        for record in self._parser_registry.search(""):
            if record.parser_id in skip_parser_ids:
                continue
            if record.revision != latest[record.family_id or record.parser_id]:
                continue
            population = self._execute_population.execute(
                residual,
                record.spec,
                parser_id=record.parser_id,
            )
            if any(
                assess_extraction(item.observation, record.spec, item.execution).issues
                for item in population.dispositions
                if item.fate == "covered"
            ):
                continue
            if population.fate_counts.covered:
                candidates.append((population.fate_counts.covered, record, population))
        if not candidates:
            return None
        entries = []
        for count, record, population in candidates:
            ids = {
                item.observation.observation_id
                for item in population.dispositions if item.fate == "covered"
            }
            entries.append((record, population, ids, _value_bytes(record, population)))
        entries.sort(key=lambda item: (len(item[2]), item[0].parser_id))
        for record, population, ids, value_bytes in entries:
            overlaps = [
                item for item in entries
                if item[0].parser_id != record.parser_id and ids & item[2]
            ]
            if not overlaps:
                return record, population
            subsets = [item for item in overlaps if ids < item[2]]
            non_subsets = [item for item in overlaps if not ids < item[2]]
            if non_subsets:
                raise AmbiguousExistingParsers(
                    (population, *(item[1] for item in non_subsets))
                )
            if subsets and all(
                value_bytes.get(observation_id, 0) >= item[3].get(observation_id, 0)
                for item in subsets
                for observation_id in ids
            ):
                return record, population
            if subsets:
                raise AmbiguousExistingParsers(
                    (population, *(item[1] for item in subsets))
                )
        _, record, population = candidates[0]
        return record, population

    def _register_existing(self, record, population: PopulationExecution) -> None:
        validate_no_top_level_payload_alternatives(record.spec)
        validate_population_coherence(population.dispositions)
        proposal = ParserProposal(
            parser=record.spec,
            interpretation=record.interpretation,
            parser_description=record.parser_description,
            semantic_profile=record.semantic_profile,
        )
        self._register_parser.execute_many(
            proposal,
            tuple(
                (item.observation, item.execution)
                for item in population.dispositions
                if item.fate == "covered"
            ),
        )

    def _register_new(self, proposal: ParserProposal, population: PopulationExecution):
        if self._family_mode in ("code", "hybrid"):
            validate_no_top_level_payload_alternatives(proposal.parser)
            validate_population_coherence(population.dispositions)
            self._check_skeleton_identity(proposal, population)
            if self._family_mode == "code":
                proposal = self._check_negative_constraints(proposal)
        return self._register_parser.execute_many(
            proposal,
            tuple(
                (item.observation, item.execution)
                for item in population.dispositions
                if item.fate == "covered"
            ),
        )
    def _check_skeleton_identity(self, proposal: ParserProposal, population: PopulationExecution) -> None:
        covered = next(
            (item for item in population.dispositions if item.fate == "covered"),
            None,
        )
        if covered is None:
            return
        candidate = build_structural_skeleton(
            covered.observation,
            proposal.parser,
            covered.execution,
        )
        for record in self._parser_registry.search(""):
            if proposal.based_on == record.parser_id:
                continue
            digest = record.skeleton_digest
            if digest is None and self._observation_resolver is not None and record.evidence:
                evidence = record.evidence[0]
                observation = self._observation_resolver.resolve(
                    evidence.raw_ref,
                    dataset_id=evidence.dataset_id,
                )
                execution = self._execute_population.execute(
                    (observation,),
                    record.spec,
                ).dispositions[0].execution
                digest = build_structural_skeleton(
                    observation,
                    record.spec,
                    execution,
                ).digest
            if digest == candidate.digest:
                raise ValueError(
                    f"duplicate_family_skeleton: {candidate.digest} "
                    f"matches {record.parser_id}"
                )

    def _check_negative_constraints(self, proposal: ParserProposal) -> ParserProposal:
        if self._observation_resolver is None:
            return proposal
        base_family = proposal.based_on
        if base_family is not None:
            base = self._parser_registry.get(base_family)
            if base is not None:
                base_family = base.family_id or base.parser_id

        for record in self._parser_registry.search(""):
            if record.family_id == base_family:
                continue
            for evidence in record.evidence[:1]:
                observation = self._observation_resolver.resolve(
                    evidence.raw_ref,
                    dataset_id=evidence.dataset_id,
                )
                result = self._execute_population.execute(
                    (observation,),
                    proposal.parser,
                )
                if result.fate_counts.covered:
                    if self._family_mode == "code" and self._can_extend(record, proposal):
                        proposal = replace(proposal, based_on=record.parser_id)
                        base_family = record.family_id or record.parser_id
                        break
                    raise ValueError(
                        f"negative_match: {observation.observation_id} "
                        f"from {record.family_id}"
                    )
                break
        return proposal

    def _can_extend(self, record, proposal: ParserProposal) -> bool:
        for evidence in record.evidence:
            observation = self._observation_resolver.resolve(
                evidence.raw_ref,
                dataset_id=evidence.dataset_id,
            )
            result = self._execute_population.execute(
                (observation,),
                proposal.parser,
            )
            if not result.fate_counts.covered:
                return False
        return True


def _value_bytes(record, population: PopulationExecution) -> dict[str, int]:
    result = {}
    for item in population.dispositions:
        if item.fate != "covered":
            continue
        positions = set()
        for value in item.execution.values:
            if record.spec.capture_role(value.field_key) in ("structural", "opaque"):
                continue
            for span in value.spans:
                positions.update(range(span.start_byte, span.end_byte))
        result[item.observation.observation_id] = len(positions)
    return result


def _ambiguous_population(populations: tuple[PopulationExecution, ...]) -> PopulationExecution:
    best_ids = {
        item.observation.observation_id
        for item in populations[0].dispositions if item.fate == "covered"
    }
    ambiguous_ids = set()
    for population in populations[1:]:
        other_ids = {
            item.observation.observation_id
            for item in population.dispositions if item.fate == "covered"
        }
        ambiguous_ids.update(best_ids & other_ids)
    dispositions = []
    for item in populations[0].dispositions:
        if item.observation.observation_id not in ambiguous_ids:
            continue
        dispositions.append(
            RecordDisposition(
                observation=item.observation,
                fate="ambiguous",
                reason_code="ambiguous_existing_parsers",
                execution=ParserExecution(
                    outcome="no_match",
                    reason_code="ambiguous_existing_parsers",
                ),
            )
        )
    return PopulationExecution(
        parser=populations[0].parser,
        dispositions=tuple(dispositions),
        fate_counts=FateCounts(ambiguous=len(dispositions)),
    )


def _feedback(population: PopulationExecution, reason: str) -> str:
    examples = []
    for item in population.dispositions:
        if item.fate != "covered":
            examples.append(
                f"{item.observation.observation_id}: {item.reason_code}; "
                f"residue={[part.text for part in item.execution.residue][:3]}"
            )
        if len(examples) == 3:
            break
    return reason + "\n" + "\n".join(examples)


def _unknown(observation: Observation) -> RecordDisposition:
    return RecordDisposition(
        observation=observation,
        fate="unknown",
        reason_code="no_progress",
        execution=ParserExecution(outcome="no_match", reason_code="no_progress"),
    )
