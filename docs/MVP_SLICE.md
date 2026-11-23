# MVP Slice: как работает текущий прототип

## Бизнес-ценность для лог-менеджера Logicore

MVP закрывает один из самых трудоёмких этапов подключения нового источника: **первичный разбор неизвестных логов и подготовку кандидата на нормализацию**. Вместо ручного исследования каждого формата и написания парсера с нуля инженер Logicore получает переиспользуемые Parser Family, доказательства извлечения и предложение маппинга в таксономию MP SIEM.

Практическая ценность для Logicore:

- **Быстрее подключение новых источников.** Система исследует весь непокрытый массив, строит обобщённые парсеры и показывает остаток, а не ограничивается одной успешно разобранной строкой.
- **Меньше ручной рутины.** LLM берёт на себя поиск синтаксической структуры, описание полей и первичный SemanticRoleMapping; повторяющиеся Family и Grok-паттерны сохраняются для следующих датасетов.
- **Прозрачное качество.** Для каждого извлечения есть RAW byte spans, для преобразований — transforms, для семантических ролей — MappingRecord и Evidence. Непокрытые строки остаются `unknown`, а спорная семантика — `inconclusive`, вместо скрытой выдачи правдоподобной догадки.
- **Контролируемое внедрение.** LLM используется только на исследовании. Итоговые ParserSpec и MappingProposal исполняются детерминированным кодом, поэтому их можно проверять, регрессировать и затем переносить в рабочий контур Logicore без вызова LLM на каждое событие.
- **Совместимость с существующим продуктом.** Это не замена Logicore, а источник проверяемых парсеров, нормализационных правил и объяснимых метаданных для его ingestion/normalization pipeline.

Экономический эффект заключается в сокращении времени до первого проверенного разбора, уменьшении объёма ручной разработки и возможности обслуживать больше форматов теми же инженерными ресурсами. Текущие прогоны подтверждают техническую осуществимость подхода; конкретные показатели экономии времени и стоимости должны измеряться на пилоте Logicore.

Документ ниже описывает **фактически реализованный и проверенный путь MVP**, а не целевую систему целиком. Целевая архитектура находится в `docs/architecture.md`; правила MP SIEM — в `docs/mp_siem_8_*.md`.

## 1. Что делает MVP

MVP исследует неизвестные строки логов и для повторяющихся синтаксических структур строит:

1. декларативный `ParserSpec`;
2. точные извлечённые значения и byte spans;
3. `ParserRecord` с Family, revision и Evidence;
4. независимый `EventSemanticProfile`;
5. для выбранной Family — `MappingProposal` в MP SIEM 8.0;
6. детерминированно проверенные normalized samples.

Главная схема:

```text
Текстовый log-файл
        ↓
Observation для каждой строки
        ↓
Residual Population — ещё непокрытые строки
        ↓
Поиск применимого существующего ParserSpec
        ↓
Если не найден: 3–5 samples → LLM Research Agent
        ↓
ParserSpec + EventSemanticProfile
        ↓
Детерминированное исполнение на всей Population
        ↓
Family policy + регрессия прежних Evidence
        ↓
ParserRecord(candidate) + новый residual
        ↓
Повтор, пока есть непокрытые строки и исследование прогрессирует
        ↓
ResearchResult: covered / unknown / ambiguous / error

Отдельно для выбранного ParserRecord:
        ↓
MP SIEM 8.0 Mapping Agent + MappingContext
        ↓
MappingProposal: fields + transforms + unmapped + issues
        ↓
Исполнение на всех Evidence
        ↓
MappingRecord + normalized samples
        ↓
candidate / inconclusive / ambiguous
```

Это исследовательский контур. Production-маршрутизация, релизы и Quality Feedback в MVP не входят.

## 2. Вход и конфигурация

### Входные данные

Текущий адаптер читает обычные текстовые файлы, например:

- `data/artifact_cisco_firewall.log`;
- `data/artifact_edr_av.log`.

Parquet-адаптер пока не реализован. Каждая физическая строка файла считается входной Observation; multiline boundary detection отдельно не выполняется.

### LLM

Используется DeepSeek через `langchain-deepseek` и `GatewayChatDeepSeek`.

Настройки читаются из `.env`:

```text
PARSER_AI_MODEL
PARSER_AI_BASE_URL
PARSER_AI_API_KEY
```

Особенности адаптера:

- ReAct-инструменты через LangGraph;
- structured response через `json_mode`;
- сохранение `reasoning_content` между tool calls;
- до трёх попыток structured response при ошибках разбора;
- `event_sink` для потокового вывода сообщений, tool calls и structured responses.

RAW передаётся внутренней LLM без маскирования. Это осознанное допущение MVP.

## 3. Этап Observation

`LogFileObservationSource` читает выбранную строку как байты. `LoadObservation` создаёт:

```text
Observation
├── observation_id = dataset_id:row_index
├── dataset_id
├── row_index
├── raw_ref = path + line_number
└── raw
    ├── kind = value | empty | null
    ├── text
    ├── encoding = utf-8
    └── byte_length
```

Правила:

- удаляется только транспортный LF/CRLF;
- используется строгое UTF-8 decoding;
- пустая строка и `NULL` различаются;
- одинаковый текст в разных строках получает разные ObservationId;
- RAW остаётся источником истины для последующих spans.

## 4. Parser и Grok Registry

Для чистого исследования agent-created Registry начинаются пустыми. При этом доступны официальные builtin Grok-паттерны:

- 317 определений Logstash legacy;
- 316 компилируются текущим адаптером;
- официальный `SHOREWALL` несовместим и не изменяется локально.

`FileGrokRegistry` и `FileParserRegistry` позволяют накапливать кандидатов между исследованиями. Для чистых экспериментов использовались новые in-memory или файловые Registry.

Каждый `ParserRecord` содержит:

```text
parser_id = sha256(canonical ParserSpec)
version = 1
family_id
revision
based_on?
spec
parser_description
interpretation
semantic_profile
evidence[]
status = candidate
```

`parser_id` определяется содержимым ParserSpec. Семантический профиль и Evidence не входят в этот hash.

## 5. Population и остаток исследования

`ResearchPopulation` работает не с одной строкой, а с массивом Observation.

На каждой итерации:

1. Текущий непокрытый массив становится residual.
2. В hybrid-режиме residual делится по structural anchor:
   - message id, например `106100` или `106023`;
   - либо маркер формата, например `IPSSI`.
3. Код проверяет существующие ParserSpec на этом residual.
4. Если существующий парсер покрывает строки, выбирается вариант `reuse`.
5. Иначе LLM получает до пяти Observation из одной структурной группы.
6. Кандидат проверяется на всём выбранном массиве, а не только на показанных samples.
7. Покрытые строки удаляются из residual и больше не передаются LLM для повторного исследования.

```text
unknown → existing parsers → samples → proposal → full Population check → residual
```

Drain3/Jaccard использовались в ранних экспериментах с предварительной группировкой, но не являются текущим обязательным компонентом пакета. В финальном hybrid-пути область исследования ограничивается structural anchors.

## 6. Как LLM строит ParserSpec

`LangChainParserProposer` получает 3–5 RAW samples и общие инструкции:

- определить синтаксис без заранее заданного списка полей;
- построить один обобщённый ParserSpec для всех samples;
- не хардкодить изменяемые значения;
- отделить envelope от payload;
- не объединять несовместимые payload альтернативами;
- проверять кандидата инструментами до финального ответа;
- не вычислять byte offsets самостоятельно;
- одновременно построить SemanticProfile.

Доступные ParserSpec:

```text
regex
grok
syslog
json
csv
kv
cef
leef
```

Поддерживается рекурсивная композиция:

```text
outer regex/grok/syslog
    └── payload_field
        └── nested ParserSpec
```

Например:

```text
syslog envelope → CEF payload
regex envelope  → JSON payload
regex envelope  → KV payload
```

### Parser tools

Агенту доступны:

```text
execute_regex
execute_grok
search_grok
register_grok
search_parsers
parse_syslog
parse_json
parse_csv
parse_kv
parse_cef
parse_leef
```

Все они делегируют исполнение общему `ExecuteParser`. Агент не имеет отдельного права публикации результата.

Найденный Grok или ParserSpec является гипотезой. Его нужно заново исполнить на текущих Observation.

## 7. Что означает доказанный разбор

`PythonParserExecutor` вычисляет:

- `ExtractedValue` с field key, lexeme и RawSpan;
- `match_span`;
- `captured_coverage`;
- `uncaptured_match_spans`;
- `unmatched_spans`;
- `residue`;
- результаты nested executions.

Для каждого значения код проверяет:

```text
RAW[start_byte:end_byte] == value.lexeme.encode(UTF-8)
```

Пересекающиеся spans объединяются без повторного подсчёта.

`full_coverage=true` означает, что внешний match покрывает всю область, а объединение терминальных captures покрывает все её байты. Дополнительно `assess_extraction()` вычисляет structural coverage и opaque spans. Кандидат считается полноценным только при `quality.complete=true`.

Captures имеют роли:

- `value` — самостоятельное значение с SemanticProfile;
- `structural` — доказанный литерал/разделитель без отдельной семантической задачи;
- `opaque` — неразобранный остаток, запрещённый для `covered`.

Широкие `.*`, `.*?` и `GREEDYDATA` требуют явной роли. Без неё кандидат получает `unclassified_broad_capture`; явный остаток получает `opaque_capture`. Поэтому `remaining_fields`, `record_body` и целый CEF extension больше не принимаются как доказательство полного разбора. Независимые content probes дополнительно находят JSON, CEF, KV, key:value, IP:port и CSV внутри value captures, чтобы роль `value` не использовалась для обхода гейта.

`ParserRecord.skeleton_digest` хранит digest структурного скелета из spans и capture roles. Одинаковый скелет у разных root приводит к `duplicate_family_skeleton`. При строгой вложенности `specific ⊂ generic` код выбирает specific первым, затем проверяет generic на остатке; равные и частично пересекающиеся варианты остаются `ambiguous`.

Родительская payload-группа не засчитывается как терминальное доказанное поле, если у неё есть вложенный parser. Структурные литералы и разделители также должны быть отдельно захвачены.

Одна capture на всю строку не проходит проверку структурной гранулярности Population.

Важно: полное покрытие доказывает объяснение байтов, но не доказывает правильность смысловых ролей.

## 8. Family policy и регистрация

Текущий рабочий режим — `hybrid`.

### Reuse

Существующий ParserSpec покрывает новые строки. Добавляется Evidence, новый parser root не создаётся. В выборе участвуют только последние revisions Family; reuse проходит те же quality/coherence checks. Любое пересечение с другим актуальным кандидатом даёт `ambiguous_existing_parsers`, а не новый root. Ошибочный reuse исключается из текущего исследования.

### Extend

LLM возвращает `based_on` прежнего parser_id. Код:

1. загружает все прежние Observation через `ObservationResolver`;
2. исполняет новый ParserSpec на каждом;
3. требует полное покрытие;
4. только затем создаёт новый ParserRecord с прежним `family_id` и новым `revision`.

Прежний ParserRecord не переписывается.

### New root

Для независимой структуры создаётся новый Family root.

### Rejected

Кандидат отклоняется, если:

- не даёт нового покрытия;
- нарушает регрессию;
- содержит запрещённые payload-альтернативы;
- покрывает Population с несовместимыми structural anchors;
- не проходит SemanticProfile/Evidence checks.

После повторных одинаковых отказов `AttemptIndex` может потребовать `new_root`.

### Итоговые судьбы строк

Каждая Observation получает один `RecordDisposition`:

```text
covered   — ParserSpec успешно и полностью покрыл RAW
unknown   — покрытие не найдено или исследование остановлено
ambiguous — неразрешённая неоднозначность
error     — техническая ошибка, например parser timeout
```

У `covered` сохраняются parser_id и Execution. Reason code хранится отдельно от Fate.

## 9. EventSemanticProfile

Вместе с ParserSpec LLM возвращает `EventSemanticProfile`, не зная MP SIEM-таксономии.

Он содержит:

```text
event_description
source_description?
action_description?
subject_description?
object_description?
outcome_description?
fields[]
```

Для каждого capture:

```text
capture_key
description
examples[]
confidence = high | medium | low
```

Модель должна описать:

- что означает значение;
- к какому участнику или аспекту события оно относится;
- как связано с другими captures;
- что остаётся неопределённым.

При регистрации код проверяет:

- каждый наблюдаемый capture имеет описание;
- нет дублей capture_key;
- examples действительно встречаются в Evidence.

Профиль является гипотезой, а не подтверждённым знанием и не готовыми полями MP SIEM.

## 10. Отдельный запуск маппинга

После исследования Parser Family маппинг **не запускается автоматически для всех записей**. `MapParser` явно вызывается для выбранного ParserRecord.

Вход:

```text
ParserRecord
├── parser_id / family_id / revision
├── semantic_profile
└── evidence[]

MappingContext
├── namespace?
├── transport?
├── source_timezone?
└── default_year?
```

`MappingContext` необходим потому, что `id`, timezone и часть обязательной нормализации не всегда следуют из RAW.

## 11. MP SIEM 8.0 Registry

Текущая целевая версия маппинга:

```text
mp-siem@8.0-26.1
```

`MarkdownTaxonomyRegistry` читает `docs/mp_siem_8_taxonomy_reference.md` и предоставляет:

- 212 полей после раскрытия диапазонов;
- типы и описания;
- девять обязательных полей нормализации;
- Auto-признаки;
- Enum и описания допустимых значений.

Обязательные поля:

```text
time
id
event_src.vendor
event_src.title
event_src.category
action
object
status
importance
```

`MarkdownEventCategoryRegistry` читает `docs/mp_siem_8_event_categories.md` и содержит 288 допустимых category paths.

Старый XLSX и golden 7.0 остаются артефактами прежней версии. Category hierarchy 7.0 не используется как эталон 8.0.

## 12. Как Mapping Agent выбирает поля

Mapper получает SemanticProfile, до трёх Evidence samples и MappingContext.

SemanticProfile не считается окончательным ответом. Mapper сначала переосмысливает событие по модели MP SIEM:

1. Определяет источник, зарегистрировавший событие — `event_src.*`.
2. Совместно выбирает `action + object + status`.
3. Понимает `status` как результат выбранного действия, а не судьбу соединения.
4. Определяет subject как исполнителя действия.
5. Заполняет атрибуты subject/object.
6. Разводит сторон взаимодействия `src/dst` и источник записи `event_src`.
7. Выбирает одну согласованную category path.
8. Заполняет остальные поля, transforms и unmapped.

### Mapping tools

```text
get_mapping_guidelines()
list_required_fields()
search_taxonomy_semantics(query)
get_taxonomy_field(key)
search_event_categories(query)
get_normalization_context()
list_transforms()
validate_mapping(proposal)
```

Семантический поиск использует LLM-ранжирование официальных описаний полей и Enum. Это не embedding-индекс и не Production retrieval.

`validate_mapping` обязателен перед финальным ответом.

## 13. MappingProposal

Финальный ответ модели содержит:

```text
taxonomy_version
interpretation
fields[]
unmapped[]
issues[]
```

Каждый `FieldMapping`:

```text
capture_key
taxonomy_key
value?
rationale
transform_refs[]
evidence_observation_ids[]
```

- `value=null` означает значение capture;
- строка `value` означает константу;
- capture может быть Evidence происхождения константы;
- transforms выбираются только из закрытого Registry.

Каждый наблюдаемый capture должен быть либо в `fields`, либо в `unmapped` с причиной.

Возможные issues:

```text
missing_context
missing_required_semantics
ambiguous_role
unsupported_transform
validation_failed
```

Модель не возвращает `confirmed`.

## 14. Детерминированное исполнение маппинга

`DeterministicTransformRegistry` поддерживает:

```text
identity
lowercase
strip_non_alphanumeric
parse_integer
parse_ip
normalize_datetime
```

`MappingValidator` исполняет MappingProposal на каждом Evidence и проверяет:

- версию таксономии;
- обязательные поля;
- запрет Auto-полей;
- captures и Evidence refs;
- дубли taxonomy keys;
- учёт всех captures;
- существование transforms;
- Enum и типы после transforms;
- DateTime в UTC;
- формат `id` и соответствие namespace/transport;
- lowercase vendor/title без пробелов;
- допустимость category path;
- число успешных Evidence.

В 8.0 `original_time` автоматический и не должен присутствовать в MappingProposal.

Результат:

```text
MappingRecord
├── mapping_id
├── parser_id / family_id
├── dictionary = mp-siem@8.0-26.1
├── fields / unmapped / issues
├── status
├── validation
├── normalized_samples[0..2]
└── semantic_profile
```

Normalized samples — плоские события с ключами вроде `subject.name`. Это исследовательский предпросмотр, не Production DTO.

### Статусы маппинга

- `candidate` — полный формально валидный кандидат без issues;
- `inconclusive` — есть неопределённость или недостающий контекст;
- `ambiguous` — модель вернула `ambiguous_role`.

Синтаксический `covered` и семантический статус не смешиваются.

## 15. Где сейчас хранятся результаты

| Данные | Расположение |
|---|---|
| Agent-created Grok | `data/grok_registry.json` |
| Parser Family и Evidence | `data/parser_registry.json` |
| Прежний MappingRegistry | `data/mapping_registry.json` |
| Итоговый Cisco hybrid run | `data/cisco_coherence_result.json` |
| Cisco events | `data/cisco_coherence_events.log` |
| Итоговый EDR run | `data/edr_av_coherence_result.json` |
| EDR events | `data/edr_av_coherence_events.log` |
| Semantic baseline 7.0 | `data/semantic_mapping_106100_result.json` |
| MP SIEM 8.0 MappingRecord | `data/semantic_mapping_v8_106100_result.json` |
| MP SIEM 8.0 Registry | `data/semantic_mapping_v8_106100_registry.json` |
| MP SIEM 8.0 events | `data/semantic_mapping_v8_106100_events.log` |

JSON Registry являются MVP-хранилищами, не реализацией целевых durable ArtifactRef/ResearchLedger.

## 16. Что фактически проверено

### Полный Cisco-файл

Файл: `data/artifact_cisco_firewall.log`.

```text
covered   = 1763
unknown   = 0
ambiguous = 0
error     = 0
```

Финальная hybrid-декомпозиция:

| Действие | Покрыто | Содержимое |
|---|---:|---|
| `new_root` | 26 | Базовый `106100` |
| `new_root` | 913 | Базовый `106023` TCP/UDP |
| `extend` | 48 | `106023` ICMP-варианты |
| `extend` | 768 | `%PIX-4-106023` и protocol 47 |
| `extend` | 4 | `106100` с optional host |
| `new_root` | 4 | IPSSI отдельно |

`106100` и IPSSI не смешиваются. Смешанная Family из более раннего baseline устранена новым чистым прогоном.

### Полный EDR/AV-файл

Файл: `data/artifact_edr_av.log`.

```text
covered   = 2129
unknown   = 0
ambiguous = 0
error     = 0
```

### Semantic mapping `106100`

Использованы пять Evidence одного ParserRecord:

```text
Semantic captures = 49
Mapped fields     = 25
Unmapped captures = 34
Evidence success  = 5/5
Validation errors = 0
Status            = inconclusive
```

Модель самостоятельно выбрала:

```text
action=deny
object=connection
status=success
subject=rule
subject.name=<ACL>
event_src.vendor=cisco
event_src.title=asa
event_src.category=Firewall
category.generic=Access
category.high=Authorization
category.low=Network
importance=low
```

Два `missing_context` объясняют итоговый `inconclusive`: неопределённость severity/importance и непрозрачных hash-полей.

При отдельном сравнении со старым golden 7.0 на сопоставимых полях совпало 14 из 15. Прямое семантическое расхождение — `importance=low` вместо `info`. Category values не сравниваются напрямую из-за разных версий иерархии.

## 17. Как запускается MVP

Переиспользуемые контракты и use cases находятся в пакете `log_research` и экспортируются через `log_research/__init__.py`.

Основные композиции описаны в `log_research/README.md`:

- загрузка Observation;
- выполнение ParserSpec;
- ResearchPopulation;
- Registry;
- MP SIEM 8.0 mapping.

Сквозные эксперименты запускались Python-драйверами на public API с записью событий и результатов в `data/`.

Важно: **сейчас нет одного CLI или Temporal workflow**, который автоматически проводит произвольный файл через оба этапа:

```text
весь файл → все Parser Families → mapping каждой Family
```

Полный файловый Discovery и маппинг выбранной Family — два отдельно вызываемых этапа. Корневой `run.py` относится к раннему общему Temporal agent example и не является таким сквозным runner.

## 18. Границы MVP

Не реализованы:

- Parquet DatasetManifest и ResearchScope;
- Temporal ResearchState/ResearchTask/Budget;
- append-only ResearchLedger;
- DatasetDispositionProjection;
- полноценные Family/Source/EventMapping как независимые Registry-сущности;
- ArtifactRef, runtime_ref и durable retention;
- Production DispatchRevision и приоритеты;
- shadow/canary/publish/rollback;
- ExecutionRecord и Production Normalized Event;
- Quality Feedback и Incident;
- holdout и систематический FP-контур;
- полный sandbox;
- структурно-сохраняющее маскирование;
- автоматический mapping всех найденных Family;
- подтверждение стабильности маппинга на разных Family и повторных LLM-прогонах.

## 19. Что остаётся под термином «нормализация»

Преобразования значений уже частично работают: IP, integer, lowercase и DateTime→UTC.

Для соответствия целевой архитектуре дополнительно нужен полный Normalized Event envelope:

```text
result_id
observation_ref
parser_id + version
family_id + family_ref
dispatch_ref + route_key
schema_ref
field_origins_ref
mapping_refs
payload
```

`field_origins_ref` должен связывать normalized values с исходными RAW spans и версионированными transforms. Сейчас transforms указаны именами без отдельной версии реализации.

Таким образом, текущий normalized sample доказывает исполняемость MappingProposal на Evidence, но ещё не является полноценным Production-результатом с lineage, маршрутом и ретро-коррекцией.

## 20. Итог

Текущий MVP доказывает работоспособность исследовательского ядра:

```text
неизвестный поток
→ синтаксические Family
→ точные парсеры и Evidence
→ семантическая интерпретация
→ проверяемый MP SIEM 8.0 MappingProposal
→ normalized research preview
```

Ключевые инварианты сохранены:

```text
LLM предлагает — код проверяет и регистрирует
полное покрытие ≠ правильная семантика
normalization ≠ semantic role
candidate ≠ validated ≠ published
синтаксический covered ≠ семантический confirmed
```

Это не уменьшенная Production-система, а переиспользуемый Discovery/MVP slice с JSON-хранилищами и ручной композицией этапов.
