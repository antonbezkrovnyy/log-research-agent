# Отчёт 012: автоматический маппинг в MP SIEM 8.0 по MD-таксономии

## Цель

После baseline из отчёта 011 проверить новый контур SemanticRoleMapping:

```text
EventSemanticProfile
    → переосмысление события по правилам MP SIEM
    → семантический поиск полей, Enum и category paths
    → MappingProposal с transforms и Evidence
    → детерминированное исполнение на всех Evidence
    → MappingRecord + normalized samples
```

Принципиальные ограничения эксперимента сохранены:

- нет family-specific инструкций для `106100`;
- нет golden-значений в prompt, tools или feedback;
- модель предлагает, код исполняет и проверяет;
- модель не присваивает `confirmed` и не публикует результат.

## Отличие от baseline 011

В baseline mapper в основном подбирал taxonomy keys под уже сформированный `EventSemanticProfile`. Поэтому исходная трактовка «source host / destination host / failed connection» воспроизводилась в итоговом маппинге.

В новом контуре `EventSemanticProfile` является только гипотезой. Mapper обязан заново определить:

- совместную конструкцию `action + object + status`;
- subject как исполнителя выбранного действия;
- различие `event_src`, `src/dst`, `subject` и `object`;
- согласованную category path;
- обязательные `time`, `id` и `importance`.

`status` относится к результату выбранного действия, а не к судьбе соединения или другого объекта.

## Источник таксономии

Целевая версия: `mp-siem@8.0-26.1`.

Использованы локальные MD:

- `docs/mp_siem_8_taxonomy_reference.md`;
- `docs/mp_siem_8_event_categories.md`;
- `docs/mp_siem_8_mapping_sequence.md`.

Загрузчики подтвердили:

```text
Полей схемы после раскрытия диапазонов: 212
Обязательных полей нормализации:         9
Значений event_src.category:            37
Допустимых category paths:             288
```

Обязательные поля 8.0:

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

В 8.0 `original_time` автоматический. Остальные Auto-поля также запрещены для ручного MappingProposal.

## Реализация

### Registry и поиск

Добавлены:

- `MarkdownTaxonomyRegistry`;
- `MarkdownEventCategoryRegistry`;
- `LangChainSemanticTaxonomySearch` с поиском по описаниям полей и Enum;
- `LangChainSemanticCategorySearch`, возвращающий только существующие полные category paths.

### MappingProposal

Кандидат теперь содержит:

- `taxonomy_version`;
- общую `interpretation`;
- `fields` с capture/константой, rationale, transform refs и Evidence refs;
- `unmapped` с причиной для каждого несопоставленного capture;
- `issues` с явной неопределённостью.

Каждый наблюдаемый capture должен быть либо сопоставлен, либо объяснительно оставлен unmapped.

### Детерминированные transforms

`DeterministicTransformRegistry` поддерживает:

```text
identity
lowercase
strip_non_alphanumeric
parse_integer
parse_ip
normalize_datetime
```

Произвольный код модели не исполняется. Для naive DateTime требуется явный `source_timezone`; для даты без года — `default_year`.

### Mapper tools

Модели доступны:

```text
get_mapping_guidelines
list_required_fields
search_taxonomy_semantics
get_taxonomy_field
search_event_categories
get_normalization_context
list_transforms
validate_mapping
```

`validate_mapping` исполняет весь кандидат на Evidence и возвращает формальные ошибки и плоские normalized samples. Вызов обязателен перед финальным structured response.

### Кодовая проверка и статусы

`MappingValidator` проверяет:

- версию таксономии;
- девять обязательных полей;
- Auto-запрет;
- существование captures и Evidence refs;
- дубли taxonomy keys;
- учёт всех captures через fields/unmapped;
- существование transforms;
- типы после преобразований;
- UTC DateTime;
- формат `id` и его соответствие MappingContext;
- lowercase без пробелов для vendor/title;
- допустимость category path;
- исполнение на каждом Evidence.

Код выставляет:

- `candidate` — полный формально валидный маппинг без issues;
- `inconclusive` — недостаточно контекста или есть нерешённые issues;
- `ambiguous` — присутствует `ambiguous_role`.

## Протокол проверки

Использован сохранённый чистый ParserRecord из отчёта 011:

```text
parser_id = sha256:33e14985f12232dccd62641f91315a095c4e2e6f2099b55adb361008ff713003
Evidence  = 5 строк 106100
SemanticProfile = 49 captures
```

Парсер заново не строился, поскольку изменился только этап маппинга. Mapping Registry был новым.

Явный контекст эксперимента:

```text
namespace       = research
transport       = syslog
source_timezone = UTC
```

Это входные допущения нормализации, а не вывод модели и не golden-подсказки.

Общее wall time mapping-прогона: примерно 148 секунд. Модель дважды обратилась к `validate_mapping` в процессе уточнения кандидата.

## Фактический результат

```text
validation.valid       = true
validation.complete    = false
Evidence success       = 5/5
Validation errors      = 0
Mapped fields          = 25
Unmapped captures      = 34
Normalized samples     = 3
MappingRecord.status   = inconclusive
```

`inconclusive` вызван не ошибками схемы или исполнения, а двумя самостоятельно возвращёнными моделью `missing_context`:

1. Не подтверждена расшифровка severity и основание выбора importance.
2. Не установлена семантика непрозрачных `hashcode1/hashcode2`.

Таким образом, контур не скрыл неопределённость и не превратил формально успешный результат в `confirmed`.

## Основные поля normalized event

| Поле | Результат |
|---|---|
| `time` | `2023-02-12T13:00:30Z` |
| `id` | `research_cisco_asa_syslog_deny_connection` |
| `event_src.vendor` | `cisco` |
| `event_src.title` | `asa` |
| `event_src.category` | `Firewall` |
| `event_src.ip` | `10.11.200.67` |
| `action` | `deny` |
| `object` | `connection` |
| `status` | `success` |
| `importance` | `low` |
| `category.generic` | `Access` |
| `category.high` | `Authorization` |
| `category.low` | `Network` |
| `subject` | `rule` |
| `subject.name` | `CSM_FW_ACL_` |
| `src.ip` | `131.9.85.43` |
| `src.port` | `14015` как Number |
| `dst.ip` | `191.189.210.52` |
| `dst.port` | `22` как Number |
| `protocol` | `tcp` |
| `msgid` | `106100` |

Дополнительно:

- `hit_count` сохранён в `numfield1`;
- source/destination interface сохранены в `datafield1/datafield2`;
- interval сохранён в `datafield3`;
- Auto-поле `original_time` не заполнялось;
- структурные разделители и неустановленные hashes оставлены unmapped.

## Сравнение с прежним golden 7.0

Сравнение выполнено отдельно после генерации. Для dynamic mappings сравнивались семантическая роль и taxonomy key, а не конкретные IP/ACL, поскольку golden относится к другой Observation.

Механическое сравнение прежних 18 семантических проверок:

```text
Совпадений:  14
Расхождений:  4
Отсутствует:  0
```

Однако три расхождения относятся к разным версиям category hierarchy. На сопоставимых полях:

```text
14 из 15 совпадений
1 содержательное расхождение: importance
```

### Исправленные расхождения baseline

| Поле | Baseline 011 | MP SIEM 8.0 run | Golden 7.0 |
|---|---|---|---|
| `status` | `failure` | `success` | `success` |
| `subject` | `host` | `rule` | `rule` |
| `object` | `host` | `connection` | `connection` |

Также появились `subject.name`, category path и importance, отсутствовавшие в baseline.

### Оставшееся прямое расхождение

| Поле | Golden 7.0 | Результат |
|---|---|---|
| `importance` | `info` | `low` |

Это решение нельзя считать подтверждённым: модель сама связала его с `missing_context`.

### Несопоставимые category values

| Поле | Golden 7.0 | Результат 8.0 |
|---|---|---|
| `category.generic` | `Connection` | `Access` |
| `category.high` | `Network Interaction Management` | `Authorization` |
| `category.low` | `Control` | `Network` |

Путь `Access / Authorization / Network` валиден в 8.0. Путь golden 7.0 отсутствует в справочнике 8.0, поэтому эти различия не являются доказанными ошибками нового маппинга.

### Идентификатор правила

```text
Golden 7.0:
PT_Cisco_ASA_FWSM_PIX_syslog_106100_Access_list

Результат:
research_cisco_asa_syslog_deny_connection
```

Идентификаторы различаются. Новый вариант соответствует формату 8.0 и экспериментальному namespace, но не воспроизводит старое правило нормализации.

Автоматические и служебные поля `original_time`, `src.host`, `dst.host`, `recv_*`, `generator`, `mime` не учитывались как пропущенные: в 8.0 они не должны заполняться MappingProposal вручную.

## Проверка результата

После прогона выполнены:

- импорт всех модулей пакета;
- проверка всех экспортов публичного API;
- round-trip `MappingRecord.to_dict/from_dict`;
- повторная загрузка сохранённого ParserRecord;
- повторное детерминированное исполнение сохранённого MappingProposal;
- сравнение повторного validation и normalized samples с сохранёнными значениями.

Все проверки прошли. Повторное исполнение подтвердило `5/5` Evidence и идентичные normalized events.

## Вывод

Для принятого MVP цель достигнута:

- семантическая модель события строится автоматически;
- общие правила MP SIEM 8.0 исправили содержательные ошибки baseline без golden-подгонки;
- MappingProposal исполняется детерминированно и сопровождается Evidence;
- неопределённость сохраняется в issues и итоговом статусе;
- normalized event соответствует формальным ограничениям схемы 8.0.

При этом это результат для одной Family `106100` и пяти Evidence. Он не доказывает стабильность на других Family, повторяемость LLM-прогонов или готовность к Production. Для полной semantic приёмки нужен golden именно версии 8.0 и проверка на других типах событий.

## Артефакты

- `data/semantic_mapping_v8_106100_result.json` — финальный MappingRecord и normalized samples;
- `data/semantic_mapping_v8_106100_registry.json` — MappingRegistry;
- `data/semantic_mapping_v8_106100_events.log` — prompt-driven process, tools и обе validation-проверки;
- `log_research/README.md` — актуальный контракт, tools и порядок расширения.
