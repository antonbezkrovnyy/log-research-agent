import re

import regex

from log_research.ports import GrokRegistry


_REFERENCE = re.compile(r"%\{([A-Z][A-Z0-9_]*)(?::([A-Za-z][A-Za-z0-9_]*))?\}")


class RegexGrokCompiler:
    def __init__(self, registry: GrokRegistry) -> None:
        self._registry = registry

    def compile(self, pattern: str) -> str:
        expanded = self._expand(pattern, stack=(), depth=0)
        if len(expanded) > 20000:
            raise ValueError("expanded Grok pattern exceeds 20000 characters")
        regex.compile(expanded.encode("utf-8"))
        return expanded

    def _expand(self, pattern: str, *, stack: tuple[str, ...], depth: int) -> str:
        if depth > 8:
            raise ValueError("Grok pattern nesting limit exceeded")

        position = 0
        result = []
        for match in _REFERENCE.finditer(pattern):
            result.append(pattern[position : match.start()])
            name, field_key = match.groups()
            if name in stack:
                raise ValueError(f"cyclic Grok reference: {name}")
            definition = self._registry.get(name)
            if definition is None:
                raise ValueError(f"unknown Grok pattern: {name}")
            expanded = self._expand(
                definition.pattern,
                stack=stack + (name,),
                depth=depth + 1,
            )
            if field_key:
                result.append(f"(?P<{field_key}>{expanded})")
            else:
                result.append(f"(?:{expanded})")
            position = match.end()
        result.append(pattern[position:])
        return "".join(result)
