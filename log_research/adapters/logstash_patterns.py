import hashlib
import json
from pathlib import Path

from log_research.domain import GrokPattern


_ASSET_ROOT = Path(__file__).parent.parent / "assets" / "logstash_legacy"


def load_logstash_legacy_patterns() -> tuple[GrokPattern, ...]:
    manifest = json.loads((_ASSET_ROOT / "manifest.json").read_text(encoding="utf-8"))
    for filename, expected_digest in manifest["files"].items():
        path = _ASSET_ROOT / filename
        actual_digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual_digest != expected_digest:
            raise ValueError(f"Logstash legacy asset digest mismatch: {filename}")

    patterns: dict[str, GrokPattern] = {}
    for filename, expected_digest in manifest["files"].items():
        if filename == "LICENSE":
            continue
        path = _ASSET_ROOT / filename
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            try:
                name, pattern = stripped.split(None, 1)
            except ValueError as error:
                raise ValueError(
                    f"invalid Logstash pattern line: {filename}:{line_number}"
                ) from error
            candidate = GrokPattern(
                name=name,
                pattern=pattern,
                description=(
                    f"Официальный Logstash legacy паттерн {name} из файла {filename}; "
                    "исходное regex-определение сохранено без изменений."
                ),
                purpose=f"Переиспользование синтаксического элемента {name} из Logstash legacy.",
                tags=("logstash", "legacy", filename, name.casefold()),
                source="logstash_legacy",
                status="builtin",
            )
            existing = patterns.get(name)
            if existing is not None and existing.pattern != candidate.pattern:
                raise ValueError(f"conflicting Logstash legacy definitions: {name}")
            patterns[name] = candidate
    return tuple(patterns[name] for name in sorted(patterns))
