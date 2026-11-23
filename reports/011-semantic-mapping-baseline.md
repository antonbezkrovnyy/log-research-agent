# Отчёт 011: baseline семантического маппинга без family-specific инструкций

## Что именно проверялось

Это не реализация «совсем без инструкций», а baseline **без частных семантических инструкций для конкретной Family**.

У модели были общие инструкции:

- построить ParserSpec с полным покрытием RAW;
- отделять envelope от payload и соблюдать Family policy;
- описать событие, его участников, действие, объект и результат;
- широко описать каждый capture в контексте события;
- искать поля таксономии по смыслу описаний;
- соблюдать типы, обязательность и допустимые Enum-значения.

У модели не было:

- упоминаний Cisco, ASA или `106100` в системных prompt;
- списка ожидаемых полей MP SIEM для этой Family;
- подсказок `denied → status=success`, `subject=rule` или `object=connection`;
- golden-значений в payload, tools или feedback;
- последующей подгонки prompt по результатам сравнения с golden.

Поэтому корректное название эксперимента: **baseline с общими архитектурными инструкциями, но без family-specific semantic instructions и без golden feedback**.

## Цель

Проверить новую цепочку:

```text
RAW → ParserSpec + независимый EventSemanticProfile
    → семантический поиск по описаниям MP SIEM
    → MappingProposal
    → формальная валидация
    → MappingRecord(candidate)
    → отдельное сравнение с golden
```

Главный вопрос: какую модель события и какой маппинг построит LLM, если не сообщать ей целевые нормализационные решения конкретной Family.

## Реализация

Добавлены:

- `EventSemanticProfile` и `FieldSemanticProfile` в `log_research/domain/semantics.py`;
- генерация профиля вместе с ParserSpec в `LangChainParserProposer`;
- сохранение профиля в `ParserRecord` и `MappingRecord`;
- проверка, что каждый наблюдаемый capture описан, а examples входят в Evidence;
- порт `SemanticTaxonomySearch`;
- адаптер `LangChainSemanticTaxonomySearch`, ранжирующий описания доступных полей через LLM;
- `search_taxonomy_semantics`, `get_taxonomy_field`, `list_taxonomy` в `LangChainMapper`;
- обязательное `rationale` у каждого `FieldMapping`;
- формальная проверку captures, обязательных полей, типов и Enum по всем Evidence;
- статус `candidate` вместо автоматического `confirmed`.

Mapper получает только `parser_id` и `EventSemanticProfile`. RAW, ParserSpec и golden на этап выбора taxonomy keys не передаются.

## Протокол эксперимента

- Вход: первые пять строк `data/artifact_cisco_firewall.log`, все относятся к `106100`.
- Parser Registry: пустой, без переиспользования прежних результатов.
- Agent-created Grok Registry: пустой; доступны официальные builtin-паттерны.
- Mapping Registry: новый чистый файл.
- Population: пять строк одного structural anchor.
- Family mode: `hybrid`.
- Таксономия: XLSX пользователя, 336 полей; для поиска доступны только поля, отмеченные как существующие.
- Golden: использован только после сохранения MappingRecord.
- Число чистых прогонов: один. Стабильность между повторными запусками пока не измерялась.

## Общий результат

```text
covered=5
unknown=0
ambiguous=0
error=0
```

Дополнительно:

```text
Описанных captures:       49
Итоговых mappings:        17
Mapping attempts:          2
semantic search calls:    20
get taxonomy calls:       10
list taxonomy calls:       2
Общее wall time:       305.6 с
```

Идентификаторы:

```text
parser_id  = sha256:33e14985f12232dccd62641f91315a095c4e2e6f2099b55adb361008ff713003
mapping_id = sha256:14d122420acb1ad23e60800618fead89f712485d434231052ac153f3892c0a49
```

Первый MappingProposal не прошёл формальную валидацию: среди прочего отсутствовали обязательные поля, а `action` и `event_src.title` были переданы как сырые captures вместо допустимых нормализованных значений. Модель получила только ошибку валидатора и на второй попытке сформировала формально допустимый результат. Golden в feedback не добавлялся.

## Что модель поняла из события

Профиль правильно описал наблюдаемую сетевую механику:

- TCP-трафик направлен от source endpoint к destination endpoint;
- решение `denied` принято по именованному access-list;
- выделены интерфейсы, IP-адреса, порты, протокол, счётчик и интервал;
- непрозрачные hash-значения и структурные разделители не получили необоснованной бизнес-семантики.

При этом модель построила собственную общую модель участников:

```text
subject = исходный endpoint трафика
object  = целевой endpoint трафика и применённая политика
outcome = трафик не разрешён, взаимодействие не состоялось
```

Это важно: расхождения `subject`, `object` и `status` появились уже в независимом `EventSemanticProfile`, до обращения к MP SIEM. Семантический поиск затем добросовестно искал поля именно для этой исходной интерпретации.

## Итоговый маппинг

| Источник | Taxonomy key | Значение |
|---|---|---|
| `timestamp` | `time` | capture |
| `timestamp` | `original_time` | capture |
| `host` | `event_src.ip` | capture |
| общее событие | `event_src.vendor` | `cisco` |
| `program_tag` | `event_src.title` | `asa` |
| общее событие | `event_src.category` | `Firewall` |
| `policy_id` | `event_src.rule` | capture |
| `message_code` | `msgid` | capture |
| `action` | `action` | `deny` |
| общее событие | `status` | `failure` |
| общее событие | `subject` | `host` |
| общее событие | `object` | `host` |
| `protocol` | `protocol` | capture |
| `src_ip` | `src.ip` | capture |
| `src_port` | `src.port` | capture |
| `dst_ip` | `dst.ip` | capture |
| `dst_port` | `dst.port` | capture |

Структурные разделители, PRI, непрозрачные hashes, `hit-cnt` и `first hit` не были сопоставлены сомнительным полям только ради увеличения числа mappings.

## Независимая сверка с golden

Сравнение проведено после генерации. Старые alias-имена golden приведены к каноническим ключам XLSX только внутри оценки, например `subject_name → subject.name` и `category_generic → category.generic`. Для dynamic mappings сравнивался taxonomy key, а не конкретный lexeme, поскольку golden-пример относится к другой Observation.

Проверялось 18 целевых полей:

```text
Совпадений:    10
Расхождений:    3
Отсутствует:    5
```

### Совпадения

- `action=deny`;
- `msgid` из message code;
- `protocol`;
- `event_src.category=Firewall`;
- `event_src.title=asa`;
- `event_src.vendor=cisco`;
- `src.ip`, `src.port`, `dst.ip`, `dst.port`.

### Расхождения

| Поле | Сгенерировано | Golden |
|---|---|---|
| `status` | `failure` | `success` |
| `subject` | `host` | `rule` |
| `object` | `host` | `connection` |

### Отсутствующие поля

- `subject.name`;
- `category.generic`;
- `category.high`;
- `category.low`;
- `importance`.

ACL был сопоставлен с `event_src.rule`, но это не эквивалентно golden-паре `subject=rule` и `subject.name=<ACL>`.

## Интерпретация результата

### 1. Общей семантики недостаточно для воспроизведения нормализационной конвенции

Из RAW естественным образом следует модель «хост-источник пытается соединиться с хостом-назначением, соединение запрещено». Из неё логично получить `subject=host`, `object=host`, `status=failure`.

Golden выражает другую модель: правило является субъектом воздействия, соединение — объектом, а `status=success` не дублирует решение `action=deny`. Это конвенция целевой нормализации, а не очевидный синтаксический факт RAW.

### 2. Ошибка не сводится к retrieval

Даже идеальный поиск по описаниям не мог гарантировать golden: profiler заранее выбрал другую модель субъекта, объекта и результата. Следовательно, качество нужно измерять раздельно:

```text
качество ParserSpec
качество EventSemanticProfile
recall кандидатов SemanticTaxonomySearch
правильность окончательного MappingRecord
```

Сводная метрика `10/18` сама по себе не показывает, какой именно этап нужно менять.

### 3. Формальная валидность не подтверждает семантику

Второй MappingProposal прошёл все кодовые проверки, но сохранил расхождения с golden. Поэтому статус `candidate` принципиален: `required + Enum + типы` не являются semantic validation.

### 4. Обязательные поля создают давление на догадку

Profiler осторожно указал, что производитель и роль устройства не доказаны, однако mapper всё равно заполнил обязательные `event_src.vendor`, `event_src.title`, `event_src.category` и `object`. Это оказалось полезно для трёх полей источника, но для `object` дало несовместимую с golden гипотезу.

Текущий контур не имеет финального состояния «обязательное поле нельзя установить»: после трёх попыток он либо принимает формально валидную гипотезу, либо завершается ошибкой. Статус `inconclusive` для такого случая ещё не реализован.

## Вывод

Новая архитектура работает end-to-end и устраняет прямую подгонку названий captures к полям таксономии. Модель действительно строит широкое самостоятельное описание события и затем ищет по описаниям MP SIEM.

Но baseline подтвердил важное ограничение:

> Независимая здравая интерпретация RAW не обязана совпадать с целевой нормализационной моделью MP SIEM.

Следовательно, следующий исследовательский шаг — не добавлять правила для `106100`, а проверить **общие инструкции интерпретации action/status/subject/object и полные правила категоризации MP SIEM** на нескольких разных Family. Такие инструкции должны происходить из общей документации таксономии, а не из golden конкретного события.

До такого контролируемого эксперимента нельзя утверждать, что SemanticRoleMapping решён или воспроизводимо совпадает с golden.

## Артефакты

- `data/semantic_mapping_106100_result.json` — полный ParserRecord, SemanticProfile и MappingRecord;
- `data/semantic_mapping_106100_registry.json` — чистый MappingRegistry;
- `data/semantic_mapping_106100_events.log` — обе mapping-попытки, tool calls и structured responses;
- `log_research/README.md` — контракт и схема расширения реализации.
