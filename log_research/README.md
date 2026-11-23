# log_research

Небольшой пакет для исследования сырых логов. Загружает строки как `Observation`, позволяет LangChain ReAct-агенту предложить декларативный `ParserSpec`, автоматически пополнять Grok и Parser registry и детерминированно проверять извлечение и покрытие RAW. Вместе с парсером модель создаёт `EventSemanticProfile`: целостное описание события и широкое описание каждого capture. Отдельный этап ищет по этим описаниям поля таксономии MP SIEM и сохраняет `MappingRecord` как семантический candidate.

Поддерживаются вложенные форматы: syslog/regex-оболочка может содержать JSON, CSV, KV, CEF, LEEF или другой regex. Temporal и Production-публикация не используются. RAW передаётся внутренней LLM без маскирования.

## Что реализовано

### Observation

- чтение выбранной строки текстового лога как байтов;
- удаление только транспортного LF/CRLF;
- строгое UTF-8 декодирование;
- различение значения, пустой строки и `NULL`;
- стабильный `ObservationId` из `(dataset_id, row_index)`;
- `RawRef` с путём и номером строки.

### ParserSpec и исполнение

- Python bytes regex с именованными группами;
- Grok-style `%{NAME:field}` с компиляцией через версионируемый registry;
- поиск и автоматическая регистрация Grok-кандидатов агентом;
- обязательные подробные описание, назначение, теги и примеры для новых Grok;
- кодовая проверка положительных и отрицательных примеров до записи candidate;
- syslog RFC3164, RFC5424 и пользовательские templates;
- JSON, CSV, KV, CEF и LEEF 1.0/2.0;
- рекурсивная композиция через `payload_field` и `payload`;
- максимум восемь вложенных уровней;
- точные абсолютные UTF-8 byte spans;
- проверка каждой лексемы срезом RAW;
- объединение пересекающихся spans без повторного подсчёта;
- `match_span`, `captured_coverage`, `uncaptured_match_spans`, `unmatched_spans` и `residue` на каждом уровне.

Родительская payload-группа является контейнером и не засчитывается как терминальное значение, если задан вложенный parser. Поэтому захват блока `json_payload` или `cef_payload` сам по себе не создаёт полного объяснённого покрытия.

`full_coverage=true` выставляет только код, когда внешний match покрывает всю область, а объединение терминальных captures покрывает все её байты. Это не подтверждает смысловые роли или работу на других строках.

### Capture roles и ExtractionQuality

Дополнительно к RAW coverage код вычисляет `ExtractionQuality`. У каждого capture может быть роль `value`, `structural` или `opaque`, заданная в `ParserSpec.capture_roles`. Поддерживаются точные ключи и wildcard-шаблоны, например `csv.r0.delimiter_*`.

- `value` — самостоятельное значение, требующее SemanticProfile и последующего маппинга;
- `structural` — доказанный литерал или разделитель, учитываемый в RAW coverage, но не требующий отдельного семантического описания;
- `opaque` — неразобранный остаток. Он не считается полноценным разбором.

Широкий capture с `.*`, `.*?` или `GREEDYDATA` обязан иметь явную роль `value` либо `opaque`. Без неё код возвращает `unclassified_broad_capture`. Явный `opaque_capture` также запрещает регистрацию как `covered`. Поэтому `remaining_fields`, `record_body` и целый CEF extension больше нельзя использовать для имитации полного разбора.

`assess_extraction()` возвращает RAW coverage, structural coverage, opaque spans и issues. `ExecuteParserOnPopulation` и `RegisterParser` принимают кандидата только при `quality.complete=true`. LLM-инструменты получают эти же quality fields.

Независимо от объявленной роли content probes ищут внутри captures JSON, CEF, KV, key:value, IP:port и CSV. Если структурированное значение занимает больше 25% RAW, кандидат получает `structured_value_capture` даже при явной роли `value`. Это не даёт обойти запрет remainder простой сменой этикетки. Пробник консервативен: свободный текст с такими маркерами требует вложенного разбора или отдельного исследования.

`build_structural_skeleton()` строит format chain и скелет из spans: structural lexemes сохраняются, value-позиции заменяются типизированными placeholders, opaque обозначается отдельно. Digest сохраняется в `ParserRecord.skeleton_digest`. Если другая Family имеет тот же skeleton, код возвращает `duplicate_family_skeleton` вместо создания независимого root.

При overlap строгая вложенность `specific ⊂ generic` разрешается без LLM, если у specific не меньше value-байтов на общих Observation и нет quality issues: сначала применяется specific, generic проверяется на остатке. Равные множества и пересечения с эксклюзивами у обеих сторон остаются `ambiguous`.

SemanticProfile проверяется только для value captures. Structural captures не требуют описания пробелов, запятых и прочих литералов. Пустые `capture_roles` не участвуют в каноническому hash, включая вложенные ParserSpec, поэтому legacy `parser_id` сохраняется.

## Архитектура

```text
log_research/
├── domain/
│   ├── observations.py        # Observation, RawValue, RawRef
│   ├── extraction.py          # ParserSpec, ParserExecution, spans, coverage
│   ├── semantics.py           # EventSemanticProfile и описания captures
│   ├── mapping.py             # TaxonomyField, MappingProposal/Record
│   ├── grok.py                # подробно описанный GrokPattern
│   ├── parser_registry.py     # ParserRecord и Evidence
│   └── research.py            # Population dispositions и ResearchResult
├── ports/
│   ├── observation_source.py  # ObservationSource
│   ├── observation_resolver.py # ObservationResolver для регрессии
│   ├── parsing.py             # ParserProposer, ParserExecutor
│   ├── grok_registry.py       # GrokRegistry
│   ├── parser_registry.py     # ParserRegistry
│   ├── taxonomy.py            # TaxonomyRegistry
│   ├── taxonomy_search.py     # SemanticTaxonomySearch
│   ├── categories.py          # EventCategoryRegistry
│   ├── transforms.py          # TransformRegistry
│   ├── mapper.py              # Mapper
│   ├── mapping_registry.py    # MappingRegistry
│   └── grok_compiler.py       # GrokCompiler
├── application/
│   ├── load_observation.py    # LoadObservation
│   ├── execute_parser.py      # ExecuteParser
│   ├── execute_regex.py       # ExecuteRegex, совместимый вариант ExecuteParser
│   ├── propose_parser.py      # ProposeParser
│   ├── register_parser.py     # сохранение ParserSpec и SemanticProfile candidate
│   ├── execute_population.py  # batch-валидация и quality dispositions
│   ├── extraction_quality.py  # structural coverage и opaque checks
│   ├── research_population.py # исследование остатка и Family policy
│   ├── map_parser.py          # независимая валидация и запись MappingRecord
│   ├── validate_mapping.py    # исполнение MappingProposal на Evidence
│   └── register_grok_pattern.py # кодовая проверка и регистрация
├── adapters/
│   ├── log_file.py            # текстовый файловый источник
│   ├── log_observation_resolver.py # восстановление Observation
│   ├── python_parser.py       # композиция, syslog, spans и coverage
│   ├── parser_primitives.py   # JSON, CSV, KV, CEF, LEEF
│   ├── grok_compiler.py       # Grok → regex
│   ├── grok_registry.py       # memory/file searchable Grok registry
│   ├── parser_registry.py     # memory/file searchable Parser registry
│   ├── taxonomy.py            # прежний XLSX TaxonomyRegistry
│   ├── markdown_taxonomy.py   # MP SIEM 8.0 Taxonomy и Category registry
│   ├── transforms.py          # детерминированные value transforms
│   ├── langchain_category_search.py # поиск допустимых category paths
│   ├── langchain_taxonomy_search.py # LLM-ранжирование описаний полей
│   ├── langchain_mapper.py    # SemanticProfile → MappingProposal
│   ├── mapping_registry.py    # файловый MappingRegistry
│   ├── logstash_patterns.py   # загрузка и digest-проверка official legacy
│   └── langchain_parser.py    # ReAct-агент, tools и streaming
├── assets/logstash_legacy/    # 22 official files, LICENSE, manifest.json
└── __init__.py                # публичный API
```

```text
adapters ───┐
            ├──> ports ───> domain
application ┘
```

Домен не импортирует application, ports или adapters. Application не зависит от LangChain, файловой системы или Temporal.

## Загрузка первой строки

Запуск из корня репозитория в Git Bash:

```bash
uv run python - <<'PY'
from log_research import LoadObservation, LogFileObservationSource

source = LogFileObservationSource("data/artifact_cisco_firewall.log")
observation = LoadObservation(
    source,
    dataset_id="cisco-firewall-smoke",
).execute(line_number=1)

assert observation.observation_id == "cisco-firewall-smoke:0"
assert observation.raw_ref.line_number == 1
assert observation.raw.byte_length == 192
print(observation.raw.text)
PY
```

## Детерминированная проверка syslog → CEF

```bash
uv run python - <<'PY'
from log_research import (
    ExecuteParser,
    LoadObservation,
    LogFileObservationSource,
    ParserSpec,
    PythonParserExecutor,
)

observation = LoadObservation(
    LogFileObservationSource("data/artifact_edr_av.log"),
    dataset_id="cef-smoke",
).execute()

spec = ParserSpec(
    kind="syslog",
    options={"variant": "rfc3164"},
    payload=ParserSpec(kind="cef"),
)
result = ExecuteParser(PythonParserExecutor()).execute(observation, spec)

assert result.outcome == "matched"
assert result.captured_coverage.full_coverage is True
assert not result.residue
assert result.nested[0].execution.captured_coverage.full_coverage is True
assert any(
    value.field_key == "cef.extension.msg.value"
    and value.lexeme == "Description Omitted"
    for value in result.values
)
print(result.captured_coverage)
PY
```

## Декларативная композиция

Вложенный JSON в syslog RFC5424:

```python
spec = ParserSpec(
    kind="syslog",
    options={"variant": "rfc5424"},
    payload=ParserSpec(kind="json"),
)
```

Regex с вложенным KV:

```python
spec = ParserSpec(
    kind="regex",
    pattern=r"^(?P<prefix>...)(?P<body>.+)$",
    payload_field="body",
    payload=ParserSpec(
        kind="kv",
        options={
            "pair_separator": " ",
            "key_value_separator": "=",
            "quotechar": '"',
            "escapechar": "\\",
        },
    ),
)
```

LLM никогда не задаёт byte offsets. Она предлагает только структуру ParserSpec; offsets вычисляет исполнитель.

## Grok registry и автопополнение

По умолчанию подключены 317 официальных паттернов из `logstash-patterns-core/patterns/legacy`, закреплённых на commit `74a4098582d3331a2b9b18c04d2446f2c0efb648`. Исходные 22 файла и Apache-2.0 LICENSE находятся в `assets/logstash_legacy/`; digest каждого файла проверяется при загрузке по `manifest.json`.

Из них 316 компилируются через `regex`; официальный `SHOREWALL` содержит исходные конструкции `.?*` и ошибку в необязательной группе, поэтому возвращает `invalid_spec`. Файл не изменяется локальным кодом.

Пример:

```python
spec = ParserSpec(
    kind="grok",
    pattern=r"(?P<lt><)%{POSINT:priority}(?P<gt>>)%{SYSLOGTIMESTAMP:timestamp}",
)
```

Для агентского пополнения используется файловый registry, который одновременно передаётся executor и proposer:

```python
from log_research import FileGrokRegistry, PythonParserExecutor

registry = FileGrokRegistry("data/grok_registry.json")
execute_parser = ExecuteParser(PythonParserExecutor(registry))
```

Агент вызывает:

- `search_grok` — lexical search по имени, описанию, назначению, тегам и примерам;
- `register_grok` — регистрацию нового reusable candidate;
- `execute_grok` — компиляцию и проверку ParserSpec.

Новый `GrokPattern` обязан содержать имя, regex/Grok pattern, подробные `description` и `purpose`, минимум два тега и два положительных примера. Код компилирует паттерн, проверяет положительные и отрицательные примеры и только затем сохраняет его. Одно и то же содержимое под существующим именем идемпотентно; перезапись другим содержимым отклоняется.

Статус `candidate` не является подтверждённым знанием или разрешением на Production. Проверка примеров не доказывает универсальность паттерна.

## Batch Discovery для unknown Population

`ExecuteParserOnPopulation` исполняет один ParserSpec на всём массиве Observation и возвращает `RecordDisposition` для каждой строки: `covered`, `unknown`, `ambiguous` или `error`, reason code и Execution. `full_line`/одна capture не считается достаточной структурной гранулярностью.

`ResearchPopulation` реализует цикл:

```text
unknown → существующие ParserSpec → остаток → 3–5 samples агенту → проверка на всём остатке → новый остаток
```

Покрытые строки получают Evidence и больше не передаются LLM. Результат сериализуется через `dataclasses.asdict` в `ResearchResult.to_dict()`.

Family policy:

- `reuse` — существующий ParserSpec покрывает строки;
- `extend` — кандидат проходит регрессию всех прежних Evidence;
- `new_root` — новая независимая Family после структурной несовместимости;
- после двух extension-отказов или двух одинаковых отказов AttemptIndex принудительно требуется `new_root`;
- прежние записи неизменны, а расширение увеличивает `revision`.

```python
observations = tuple(load.execute(line) for line in range(1, 51))
research = ResearchPopulation(
    proposer,
    ExecuteParserOnPopulation(execute_parser),
    parser_registry,
    RegisterParser(
        parser_registry,
        execute_parser,
        LogFileObservationResolver(),
    ),
)
result = research.execute(observations)
assert result.fate_counts.total == 50
json.dumps(result.to_dict(), ensure_ascii=False)
```

`LangChainParserProposer.propose_family()` принимает 3–5 Observation и возвращает один общий ParserSpec и независимый от таксономии `EventSemanticProfile`. Tools исполняют кандидат на всех предоставленных samples. Дополнительный feedback включает отказы регрессии и режим принудительного `new_root`.

### Family mode и структурная coherence

- `family_mode="code"` применяет кодовые negative checks и автоматический `based_on` после регрессии; используется для baseline, потому что может чрезмерно объединять Family.
- `family_mode="llm"` отключает кодовые Family-вето; LLM решает стратегию сама.
- `family_mode="hybrid"` оставляет стратегию за LLM, но код отклоняет payload-альтернативы и проверяет структурную coherence.
- В hybrid residual сначала разделяется по независимым structural anchors: message id (`106100`, `106023`) или маркеру формата (`IPSSI`). Каждая Population исследуется отдельно.
- При разных anchors внутри покрытой Population кандидат получает `split_required`, а не сохраняется. Поэтому `106100` и `IPSSI` не объединяются, а `106100` расширяется через `based_on` при совместимом envelope. Для CSV дополнительно учитываются record type и число колонок: `CSV:TRAFFIC:105` и `CSV:THREAT:121` являются разными anchors.
- При reuse используются только последние revisions Family и те же quality/coherence checks, что для нового кандидата. Пересечение выбранного ParserSpec с любым другим актуальным кандидатом даёт `ambiguous_existing_parsers`, а не новый root. При ошибке reuse ParserSpec исключается из текущего исследования.
- Старые revisions остаются в Registry как история, но не участвуют в выборе reuse. Две конкурирующие последние ветви одной Family приводят к `ambiguous` вместо неявного выбора.
- Final residual не может содержать `covered`: остаются только `unknown` или `error`, даже если последний кандидат был отклонён.

Offline-проверка старого negative corpus находится в `data/all_files_gate_checks.json`. На сохранённых 4918 Observation подтверждены `unclassified_broad_capture` для Palo Alto и EDR, `ambiguous` для дублей ICMP и sibling revisions, `split_required` для четырёх Palo Alto schemas и успешный `reuse` в изолированном Registry. Два дополнительных записи-дубликата со старой ошибкой canonical identity сохранены как исследовательские артефакты; текущая рекурсивная сериализация сохраняет legacy IDs остальных ParserSpec.

## ParserRegistry и поиск похожих кандидатов

`FileParserRegistry` сохраняет ParserSpec в JSON, по умолчанию предлагается `data/parser_registry.json`. Каждая запись содержит:

- content-addressed `parser_id = sha256(canonical ParserSpec)` и `version=1`;
- `family_id` корня Family, `based_on` предыдущего ParserSpec и монотонный `revision` при расширении;
- сам рекурсивный ParserSpec;
- `parser_description` с описанием форматов, captures, разделителей и вариативности;
- `interpretation` события простым языком;
- `semantic_profile` с целостным описанием события и каждого capture;
- Evidence с Observation, RawRef и результатом исполнения;
- статус `candidate`.

`RegisterParser` принимает только `matched + full_coverage=true`. Повтор того же Observation не дублирует Evidence; новое Observation добавляется к существующей записи. Найденный парсер можно повторно исполнить через общий `ExecuteParser`.

При неизменном переиспользовании ParserSpec Family получает новую Evidence без нового parser_id. При расширении агент возвращает `based_on` прежнего parser_id. Код загружает все прежние Observation через `ObservationResolver`, исполняет новый ParserSpec на каждой и требует полное покрытие. Только после регрессии создаётся новый ParserRecord с прежним `family_id` и новым content-addressed `parser_id`; прежняя запись не перезаписывается.

Поиск обычный текстовый, без embeddings и семантического индекса. Запрос сопоставляется с описанием события, описанием ParserSpec, типом и pattern. Grok registry использует такой же файловый lexical search по своим описаниям, тегам и примерам.

```python
parser_registry = FileParserRegistry("data/parser_registry.json")
register_parser = RegisterParser(parser_registry)
similar = parser_registry.search("Cisco ASA access-list denied")
```

Агент может вызвать `search_parsers` и использовать похожий ParserSpec как гипотезу, но обязан заново исполнить его на текущей RAW. Сохранение candidate не означает `validated` или `published`.

## EventSemanticProfile и SemanticRoleMapping

Семантический анализ и нормализация являются разными этапами:

```text
RAW + ParserSpec
      ↓
EventSemanticProfile — описание события без знания MP SIEM
      ↓
переосмысление action/object/status/subject по правилам MP SIEM 8.0
      ↓
семантический поиск полей, Enum и category paths
      ↓
MappingProposal + transform_refs + unmapped + issues
      ↓
исполнение на всех Evidence → MappingRecord + normalized samples
```

`EventSemanticProfile` содержит:

- `event_description` — что произошло, роль источника и участников;
- `source_description`, `action_description`, `subject_description`, `object_description`, `outcome_description` — общие аспекты события или `null`;
- `fields` — описание каждого capture в контексте события, точные примеры lexeme и confidence.

Профиль является гипотезой, а не готовыми значениями MP SIEM. Mapper обязан заново выбрать совместную конструкцию `action/object/status`, затем определить subject как исполнителя выбранного действия. `status` относится к результату действия, а не к судьбе соединения или объекта.

При регистрации ParserSpec код проверяет, что все наблюдаемые captures описаны, а examples присутствуют в Evidence. Профиль сохраняется в `ParserRecord` и может использоваться с другой таксономией без повторного построения парсера.

### MP SIEM 8.0 Registry

`MarkdownTaxonomyRegistry` загружает `docs/mp_siem_8_taxonomy_reference.md` как версию `mp-siem@8.0-26.1`: 212 полей после раскрытия диапазонов, типы, описания, девять обязательных полей нормализации, Auto-признаки, Enum и описания значений. `MarkdownEventCategoryRegistry` загружает 288 допустимых путей из `docs/mp_siem_8_event_categories.md`.

Обязательные поля 8.0: `time`, `id`, `event_src.vendor`, `event_src.title`, `event_src.category`, `action`, `object`, `status`, `importance`. В 8.0 `original_time` автоматический и не должен заполняться MappingProposal. Старый XLSX и golden 7.0 поддерживаются только как артефакты прежней версии, а не как эталон категорий 8.0.

`LangChainSemanticTaxonomySearch` ранжирует описания полей и Enum. `LangChainSemanticCategorySearch` возвращает только полные пути `category.generic/high/low`, проверенные registry.

### Mapper tools и процесс

`LangChainMapper` получает SemanticProfile, до трёх Evidence samples и явный `MappingContext` (`namespace`, `transport`, `source_timezone`, `default_year`). Ему доступны:

- `get_mapping_guidelines()` — общие правила из `mp_siem_8_mapping_sequence.md`;
- `list_required_fields()` — обязательные поля текущей версии;
- `search_taxonomy_semantics(query)` и `get_taxonomy_field(key)`;
- `search_event_categories(query)`;
- `get_normalization_context()`;
- `list_transforms()` — закрытый набор детерминированных преобразований;
- `validate_mapping(proposal)` — исполнение кандидата на всех Evidence и возврат ошибок и normalized samples.

`DeterministicTransformRegistry` поддерживает `identity`, `lowercase`, `strip_non_alphanumeric`, `parse_integer`, `parse_ip`, `normalize_datetime`. Произвольный код модели не исполняется.

`MappingProposal` содержит taxonomy version, interpretation, fields, unmapped captures и issues. Каждый `FieldMapping` содержит capture/константу, rationale, transform refs и Evidence refs. Каждый наблюдаемый capture должен быть либо сопоставлен, либо явно оставлен unmapped.

`MappingValidator` проверяет девять обязательных полей, Auto-запрет, captures, Evidence refs, дубли, transforms, типы после преобразований, UTC DateTime, формат `id`, lowercase vendor/title и согласованность category path на каждом Evidence. Результат включает до трёх плоских normalized samples.

Статус выставляет код:

- `candidate` — формально валидно, полно и исполнено на всех Evidence;
- `inconclusive` — не хватает контекста/семантики или есть нерешённые issues;
- `ambiguous` — модель вернула `ambiguous_role`.

Формальная валидация не подтверждает семантику и не даёт `confirmed`. Golden не передаётся profiler, search, mapper или validator и используется только отдельно, с учётом версии таксономии.

### Запуск

```bash
uv run python - <<'PY'
from log_research import (
    FileMappingRegistry,
    FileParserRegistry,
    LangChainMapper,
    MapParser,
    MappingContext,
    MarkdownEventCategoryRegistry,
    MarkdownTaxonomyRegistry,
)

taxonomy = MarkdownTaxonomyRegistry("docs/mp_siem_8_taxonomy_reference.md")
categories = MarkdownEventCategoryRegistry("docs/mp_siem_8_event_categories.md")
context = MappingContext(
    namespace="research",
    transport="syslog",
    source_timezone="UTC",
)
record = FileParserRegistry("data/parser_registry.json").get("sha256:...")
mapper = LangChainMapper.from_env(taxonomy, categories, context)
mapping = MapParser(
    mapper,
    taxonomy,
    FileMappingRegistry("data/mapping_registry.json"),
    mapper.transforms,
    categories,
    context,
    mapper.validator,
).execute(record)
print(mapping.to_dict())
PY
```

LLM-ранжирование полного каталога на каждый запрос остаётся простым MVP-адаптером, а не дешёвым Production retrieval. Его можно заменить embedding-индексом через `SemanticTaxonomySearch`, не меняя application.

## ReAct-агент и потоковый вывод

Настройки модели читаются из окружения или `.env`:

- `PARSER_AI_MODEL`;
- `PARSER_AI_BASE_URL`;
- `PARSER_AI_API_KEY`.

Агенту доступны `execute_regex`, `execute_grok`, `search_grok`, `register_grok`, `search_parsers`, `parse_syslog`, `parse_json`, `parse_csv`, `parse_kv`, `parse_cef` и `parse_leef`. Это инструменты исследования и регистрации candidates, а не права Production-публикации.

### DeepSeek thinking mode

Для DeepSeek используется нативный `langchain-deepseek` и `GatewayChatDeepSeek`:

- `reasoning_content` сохраняется в исходящем payload для всех assistant-сообщений, как требует [DeepSeek Thinking Mode](https://api-docs.deepseek.com/guides/thinking_mode/) при tool calls;
- structured output работает через `json_mode`, поскольку thinking mode не принимает принудительный `tool_choice` из function-calling structured output;
- `response_format=(prompt, schema)` добавляет отдельное system-сообщение с требованием `json`, необходимым шлюзу;
- отключать thinking или отказываться от structured response не требуется.

Проверены сохранение reasoning в payload и реальный ReAct-прогон с `full_coverage=true`.

`event_sink` принимает события `agent`, `tools` и `generate_structured_response`. Пример выводит текст модели, аргументы вызовов и ответы инструментов сразу по мере выполнения:

```bash
uv run python - <<'PY'
import json

from log_research import (
    ExecuteParser,
    FileGrokRegistry,
    FileParserRegistry,
    LangChainParserProposer,
    LoadObservation,
    LogFileObservationResolver,
    LogFileObservationSource,
    ProposeParser,
    PythonParserExecutor,
    RegisterParser,
)


def show_event(event):
    for node, update in event.items():
        print(f"\n--- {node} ---", flush=True)
        if not isinstance(update, dict):
            print(update, flush=True)
            continue
        for message in update.get("messages", []):
            if message.content:
                print(f"{message.__class__.__name__}: {message.content}", flush=True)
            for call in getattr(message, "tool_calls", []):
                print(
                    f"TOOL {call['name']}: "
                    + json.dumps(call["args"], ensure_ascii=False),
                    flush=True,
                )
        if "structured_response" in update:
            print(
                "STRUCTURED: "
                + json.dumps(update["structured_response"], ensure_ascii=False),
                flush=True,
            )


observation = LoadObservation(
    LogFileObservationSource("data/artifact_cisco_firewall.log"),
    dataset_id="cisco-firewall-smoke",
).execute()
registry = FileGrokRegistry("data/grok_registry.json")
parser_registry = FileParserRegistry("data/parser_registry.json")
execute_parser = ExecuteParser(PythonParserExecutor(registry))
proposer = LangChainParserProposer.from_env(
    execute_parser,
    event_sink=show_event,
    grok_registry=registry,
    parser_registry=parser_registry,
)
attempt = ProposeParser(
    proposer,
    execute_parser,
    RegisterParser(
        parser_registry,
        execute_parser,
        LogFileObservationResolver(),
    ),
).execute(observation)

print(json.dumps(attempt.to_dict(), ensure_ascii=False, indent=2))
assert attempt.execution.captured_coverage.full_coverage is True
assert not attempt.execution.residue
PY
```

Без `event_sink` тот же сценарий выполняется без вывода промежуточных событий. Лимит графа — 60 шагов; превышение является ошибкой исследования, а не принятием последнего кандидата.

## Публичный API

- `LoadObservation`, `LogFileObservationSource` — загрузка Observation.
- `ObservationResolver`, `LogFileObservationResolver` — восстановление прежних Observation для регрессии.
- `ParserSpec` — рекурсивный декларативный кандидат.
- `ExecuteParser`, `PythonParserExecutor` — исполнение и проверка.
- `ProposeParser`, `ParserProposer` — предложение и независимый повторный прогон.
- `LangChainParserProposer` — ReAct-агент со специализированными tools и streaming.
- `GrokPattern`, `GrokRegistry`, `FileGrokRegistry`, `InMemoryGrokRegistry` — описание, поиск и хранение паттернов.
- `load_logstash_legacy_patterns` — проверенная загрузка 317 официальных legacy-определений.
- `RegisterGrokPattern`, `GrokCompiler`, `RegexGrokCompiler` — кодовая проверка и компиляция Grok.
- `ParserRegistry`, `FileParserRegistry`, `InMemoryParserRegistry`, `RegisterParser` — хранение и текстовый поиск ParserSpec.
- `ParserRecord`, `ParserEvidence` — candidate, SemanticProfile, описания и доказательства исполнения.
- `EventSemanticProfile`, `FieldSemanticProfile` — независимое описание события и captures.
- `TaxonomyField`, `TaxonomyRegistry`, `MarkdownTaxonomyRegistry` — схема MP SIEM 8.0, обязательность, Auto и Enum.
- `EventCategoryPath`, `EventCategoryRegistry`, `MarkdownEventCategoryRegistry` — допустимые category paths.
- `SemanticTaxonomySearch`, `LangChainSemanticTaxonomySearch`, `LangChainSemanticCategorySearch` — семантический поиск по описаниям.
- `MappingContext`, `TransformRegistry`, `DeterministicTransformRegistry` — контекст и детерминированные преобразования.
- `FieldMapping`, `MappingProposal`, `MappingIssue`, `UnmappedCapture` — обоснованное правило нормализации Family.
- `MappingValidator`, `MappingValidation`, `NormalizedEventPreview` — исполнение на Evidence и плоские normalized samples.
- `Mapper`, `LangChainMapper`, `MapParser`, `MappingRecord`, `MappingRegistry`, `FileMappingRegistry` — предложение, статус и хранение маппинга.
- `ExecuteParserOnPopulation`, `ResearchPopulation`, `AttemptIndex` — batch-валидация и Family policy.
- `ResearchResult`, `ResearchStep`, `RecordDisposition`, `FateCounts` — итоги исходов Population с JSON-сериализацией.
- `ParserAttempt` — ParserSpec, результат исполнения, интерпретация события и описание парсера.
- `ParserExecution`, `NestedExecution`, `ExtractedValue`, `RawSpan` — результат разбора.
- `CapturedCoverage`, `ResidueSpan` — покрытие и непокрытые данные.
- `CaptureRole`, `ExtractionQuality`, `assess_extraction` — value/structural/opaque, structural coverage и quality gates.
- `ExecuteRegex`, `PythonRegexExecutor`, `RegexExecution`, `RegexExecutor` — совместимые имена для прежнего regex API.

## Ограничения

- Полное RAW coverage не доказывает обобщаемость, правильность границ или семантику. `quality.complete` дополнительно запрещает непрозрачные остатки, но самостоятельное свободное текстовое поле всё равно требует отдельной семантической оценки.
- Автоматически зарегистрированные Grok и ParserSpec имеют статус `candidate`; MappingRecord может быть `candidate`, `inconclusive` или `ambiguous`. Описания, интерпретация и маппинг являются предложениями модели, а не подтверждёнными фактами.
- Поиск по Grok и Parser registry простой текстовый; смысловое сходство без общих слов он не обнаруживает. Taxonomy search семантический, но пока использует затратное LLM-ранжирование каталога на каждый запрос.
- Grok-атом может оставлять собственные литералы в residue: внешний ParserSpec должен учесть их для полного покрытия.
- JSON-парсер проверяет JSON через стандартный decoder и возвращает точные lexical tokens; нормализованный объект и пути полей пока не формируются.
- CEF extension использует грамматическую границу «whitespace + ключ + `=`»; спорные значения требуют отдельных проверок и справочников.
- Для CSV и KV доступны настройки separators/quoting/escaping, но не все возможные диалекты.
- Для regex установлен timeout 1 секунда; это снижает риск backtracking, но не заменяет Production sandbox и изоляцию ресурсов.
- Набор value transforms ограничен; для новых форматов даты/времени и типов нужны отдельные детерминированные адаптеры. Независимое подтверждение семантики, holdout и Production release gates не реализованы.

## Как расширять

- Новый источник: реализовать `ObservationSource`.
- Новый тип ParserSpec: расширить доменный контракт и добавить детерминированный адаптер.
- Новый вложенный формат: вернуть терминальные `ExtractedValue` с абсолютными spans; контейнер не должен скрывать внутренний residue.
- Новый LLM-инструмент: делегировать существующему `ExecuteParser`, не создавая отдельную логику исполнения.
- Тесты: домен и application проверять fake-портами; structured parsers — фиксированными байтами; LLM — отдельными сквозными прогонами с потоковым событием.
