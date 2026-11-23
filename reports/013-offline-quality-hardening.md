# Отчёт 013: исправление качества Parser Registry без LLM

## Цель

После общего прогона четырёх файлов было обнаружено, что `100% covered` не означает корректный набор парсеров. Целью работы было устранить системные причины дефектов и проверить исправления на сохранённых отрицательных примерах без вызова LLM.

Исходные Registry и Research-артефакты не удалялись и не очищались. Они сохранены как negative regression corpus.

## Область анализа

Проверены сохранённые результаты:

```text
Cisco      1763 строк
EDR/AV     2129 строк
Juniper      26 строк
Palo Alto  1000 строк
Итого       4918 Observation
```

До исправлений в Registry было обнаружено 20 ParserRecord и 14 Family. При анализе последних revisions:

```text
Observation с одним совпадением:     3034
Observation с несколькими совпадениями: 1884
Доля множественных совпадений:        38,3%
```

Причина: часть пересечений связана с историей revisions, но остаются дубли root, конкурирующие sibling revisions и пересечения разных Family.

## Что было не так

### 1. Полное RAW coverage принималось за полноценный разбор

Кандидаты могли содержать:

```text
remaining_fields = .*
record_body      = GREEDYDATA
cef_extension    = .*
```

Все байты формально покрывались, но внутренняя структура payload не разбиралась.

Конкретные последствия:

- Palo Alto: 916 строк `TRAFFIC` и 84 строки `THREAT` оказались в одной Family;
- остаток Palo Alto имел пять вариантов длины по числу разделителей;
- 18,4% байтов Palo Alto попадало в `remaining_fields`;
- часть EDR сохраняла весь CEF extension или Symantec body одним полем;
- generic `record_body` мог пересекаться даже с IPSSI из другого файла.

### 2. SemanticProfile был перегружен структурным шумом

Модель должна была описывать каждый пробел, запятую и `csv.delimiter_N`. Для широких CSV это приводило к огромным structured responses, дублированию capture keys и ошибкам формирования результата.

### 3. Tie превращался в новую Family

При одинаковом покрытии пересекающихся парсеров `_best_existing()` возвращал `None`. Далее LLM могла создать новый root вместо разрешения конфликта.

В результате одни и те же 40 строк Cisco ICMP были представлены тремя независимыми Family:

```text
9099d7e63fd…
9232ab91a33…
9a48acd8dad…
```

### 4. Проверялся только tie по количеству строк

Два ParserSpec EDR с `revision=3` покрывали 888 и 918 строк и пересекались на 863. Поскольку количество покрытий различалось, более широкий кандидат выигрывал молча.

### 5. Reuse обходил часть structural coherence

Проверки payload anchors и payload alternatives применялись к новым кандидатам, но не в полной мере к существующим ParserSpec при reuse. Поэтому generic parser мог распространяться на несовместимые структуры.

### 6. Structural anchors были слишком слабыми

Прежний anchor использовал message id или uppercase token с двоеточием. Он:

- не различал `TRAFFIC` и `THREAT`;
- не учитывал CSV schema length;
- не распознавал CEF как отдельный маркер;
- мог ошибочно выбирать `IP` из подписи `Local Host IP:`.

### 7. Повторная регистрация могла менять parser_id

После добавления `capture_roles` пустые роли удалялись из канонической сериализации только на верхнем уровне. Вложенные пустые `capture_roles` меняли hash и создавали дубликаты с другим parser_id.

Сохранённые свидетельства этой ошибки:

```text
bf530d749120…
f2cb1ff6b053…
```

### 8. Длительный прогон выявил операционные дефекты

Дополнительно были обнаружены:

- сетевые `OpenAITimeoutError` и `OpenAIConnectionError`;
- `structured_response=null` без retry;
- доменные ошибки SemanticProfile без retry;
- параллельная запись двух Grok candidates в один `.tmp`;
- проверка SemanticProfile при reuse только по новым Evidence вместо накопленной Family Evidence;
- потеря фонового процесса при перезагрузке компьютера.

## Что исправлено

### 1. Capture roles

`ParserSpec` теперь поддерживает `capture_roles`:

```text
value       — самостоятельное смысловое значение;
structural  — доказанный литерал или разделитель;
opaque      — неразобранный остаток.
```

Поддерживаются точные имена и wildcard-шаблоны, например:

```text
csv.r0.delimiter_* = structural
```

Широкий capture `.*`, `.*?`, `GREEDYDATA` или обёрнутый GREEDYDATA обязан иметь явную роль `value` либо `opaque`.

Явная роль `value` допускается для самостоятельного свободного текстового значения, но не отменяет необходимости последующей семантической оценки.

### 2. ExtractionQuality

Добавлен `assess_extraction()` и отдельный результат:

```text
raw_full_coverage
structural_coverage
opaque_spans
issues
complete
```

Ошибки включают:

```text
incomplete_raw_coverage
unclassified_broad_capture
opaque_capture
```

`ExecuteParserOnPopulation` и `RegisterParser` больше не принимают кандидата как `covered`, если `quality.complete=false`.

LLM-инструменты получают те же quality fields и должны добиваться `quality.complete=true`, а не только `full_coverage=true`.

### 3. SemanticProfile только для значений

Structural captures не требуют отдельного SemanticProfile. Проверка сосредоточена на value captures, их примерах и описании в контексте события.

Это уменьшает structured response и устраняет необходимость описывать каждый разделитель по отдельности.

### 4. Overlap вместо новых root

При выборе существующих парсеров:

- используются только последние revisions каждой Family;
- проверяется пересечение выбранного кандидата со всеми остальными актуальными кандидатами, а не только tie;
- любое неразрешённое пересечение приводит к `ambiguous_existing_parsers`;
- новый root автоматически не создаётся;
- конкурирующие последние ветви одной Family также дают `ambiguous`.

Старые revisions остаются в Registry как история, но не участвуют в выборе reuse.

### 5. Одинаковые checks для reuse

Reuse теперь проходит payload alternative и Population coherence checks. Если существующий ParserSpec не проходит проверку, он исключается из дальнейшего поиска в текущем исследовании, чтобы не создавать бесконечный повтор.

### 6. Усиленные structural anchors

Добавлены:

```text
CEF
CSV:<record_type>:<column_count>
```

Для CSV учитывается quoting через стандартный `csv.reader`. Служебные `IP:`, `TCP:`, `UDP:` больше не становятся ложным anchor.

Например, Palo Alto теперь разделяется на:

```text
CSV:TRAFFIC:105 — 171 строка
CSV:TRAFFIC:115 — 745 строк
CSV:THREAT:111  —  50 строк
CSV:THREAT:121  —  34 строки
```

### 7. Сохранение legacy identity

`ParserSpec.to_dict()` рекурсивно удаляет пустые `capture_roles` из канонического представления, включая вложенные specs.

У исходных записей identity сохраняется. Два corrupt duplicates, созданные до исправления, не удалены и зафиксированы отдельно в проверке.

### 8. Надёжность исполнения

Ранее в ходе того же исследования были исправлены:

- retry для timeout и connection errors;
- retry для null и доменных ошибок structured response;
- lock вокруг Grok register+save;
- проверка SemanticProfile при reuse по объединённой прежней и новой Evidence;
- checkpoint после каждого файла в `tools/research_all_files.py`.

## Что проверено после исправлений

### Broad remainder

| Кандидат | Capture | Результат |
|---|---|---|
| Palo Alto `f7d0966d0aa7…` | `remaining_fields` | `unclassified_broad_capture` |
| EDR `be9558b83a77…` | `cef_extension` | `unclassified_broad_capture` |
| EDR `c6d793b24180…` | `record_body` | `unclassified_broad_capture` |

Для первых Evidence этих кандидатов обнаружены 260, 490 и 144 opaque byte соответственно.

### Дубли ICMP

Полный контур исследования на 40 Observation:

```text
covered   = 0
ambiguous = 40
new ParserRecord = 0
```

### Sibling revisions EDR

```text
ambiguous = 918
new ParserRecord = 0
```

### Palo Alto split

Принудительная coherence-проверка покрытой Population возвращает:

```text
split_required: incompatible payload anchors
CSV:THREAT:111, CSV:THREAT:121, CSV:TRAFFIC:105, CSV:TRAFFIC:115
```

### Положительные контроли

- Существующий корректный ParserSpec `e92da9a1be19…` сохраняет `quality.complete=true`.
- В изолированном Registry Juniper reuse даёт `26/26 covered` без новых записей.
- `structural` capture не требует SemanticProfile.
- Явный `value` для самостоятельного текста проходит проверку.
- Явный `opaque` отклоняется.

### Общая совместимость

- Все модули и публичный API импортируются.
- MP SIEM 8.0 MappingProposal повторно исполняется на `5/5` Evidence.
- Legacy canonical identity подтверждена для исходных записей, кроме двух сохранённых corrupt duplicates.
- `git diff --check` не выявил ошибок оформления изменений.

## Что не исправлено этим этапом

- Новый чистый прогон всех 11 файлов не выполнялся.
- Доступ к LLM не использовался.
- Текущий общий Registry остаётся исследовательским negative corpus, а не Production-набором.
- Существующие ParserSpec не были автоматически объединены или исправлены задним числом.
- MP SIEM mapping не запускался для всех текущих Family.
- Семантическая правильность свободных текстовых value-полей по-прежнему требует отдельной проверки.
- Structural anchors остаются MVP-эвристикой, а не универсальным fingerprint для любых будущих форматов.
- Production routing, release decisions и Quality Feedback не реализованы.

## Следующий шаг

После восстановления доступа к LLM нужен новый прогон всех файлов с пустым agent-created Registry и уже действующими quality gates.

Приёмка должна включать одновременно:

```text
полный входной учёт;
точные RAW spans;
quality.complete для covered;
отсутствие opaque payload;
отсутствие неразрешённых overlaps;
отсутствие дублей Family;
одну выбранную revision на область;
структурно согласованные Population;
отдельные семантические статусы.
```

До такого прогона нельзя заявлять, что новый качественный комплект парсеров уже построен.

## Артефакты

- `data/all_files_quality_analysis.json` — первичный overlap/replay/opacity анализ;
- `data/all_files_gate_checks.json` — проверки новых quality gates и legacy identity;
- `docs/mvp_pipeline.svg` — визуальная схема работы MVP на примере;
- `log_research/README.md` — актуальные контракты CaptureRole и ExtractionQuality;
- `docs/MVP_SLICE.md` — обновлённый путь MVP.
