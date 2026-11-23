# Отчёт 006: incremental Family и регрессия ParserSpec

## Цель

Реализовать формирование Family через существующие ParserRecord:

- первое сообщение создаёт ParserSpec candidate;
- следующее сообщение через описание находит похожий кандидат;
- неизменный ParserSpec при успешном исполнении получает новую Evidence;
- расширение ParserSpec создаёт новый content-addressed кандидат с `based_on`;
- расширение принимается только после полного покрытия всех прежних Observation;
- прежний ParserRecord не перезаписывается.

Drain3 и другая предварительная кластеризация не использовались.

## Изменения контрактов

### ParserProposal

Добавлено необязательное:

```text
based_on: parser_id предыдущего ParserSpec | null
```

### ParserRecord

Добавлены:

```text
based_on  = предыдущий parser_id | null
family_id = parser_id корня Family
```

Для первого ParserSpec `family_id` равен его собственному `parser_id`. При расширении сохраняется `family_id` корня, а `parser_id` вычисляется заново по каноническому содержимому нового ParserSpec.

Старые файлы Registry остаются совместимыми: при отсутствии `family_id` загрузчик использует `parser_id` записи.

### ObservationResolver

Новый порт:

```text
resolve(RawRef, dataset_id) → Observation
```

Файловый адаптер `LogFileObservationResolver` восстанавливает прежнюю RAW-строку по пути и номеру строки. Это необходимо для фактического повторного исполнения, а не проверки по старому результату.

### RegisterParser

При `based_on` код:

1. загружает прежний ParserRecord;
2. получает все его Evidence;
3. восстанавливает каждую прежнюю Observation;
4. исполняет новый ParserSpec на каждой прежней RAW;
5. требует `matched + full_coverage=true`;
6. добавляет новые результаты регрессии в Evidence нового ParserRecord;
7. исполняет текущую Observation и добавляет её Evidence;
8. сохраняет новый ParserRecord с прежним `family_id`.

Если прежняя Observation не покрывается, расширение отклоняется с ошибкой:

```text
parser extension breaks previous Observation: <observation_id>
```

При неизменном ParserSpec content-addressed ID остаётся прежним, поэтому Registry просто добавляет новую Evidence.

## Дополнение промпта агента

```text
Если доступен ParserRegistry, вызови search_parsers с текстовым описанием наблюдаемой структуры. Найденный похожий ParserSpec является только гипотезой: его нужно заново исполнить на текущей RAW и получить full_coverage=true. Если расширяешь существующий ParserSpec для нового варианта той же Family, верни based_on с его parser_id; код проверит новый ParserSpec на всех прежних Observation. При неизменном переиспользовании based_on не нужен.
```

Финальный structured response содержит nullable `based_on`.

Во время первого прогона выявилась несовместимость LangChain с `NotRequired[str | None]` на Python 3.14. Контракт исправлен на обязательное nullable-поле `based_on: str | None`, после чего structured response успешно сформировался.

# Реальный прогон: вторая строка Cisco ASA

## Существующий кандидат

```text
parser_id:
sha256:b7dd06d6ad619ac1f47e820c684efb3e5b5be0223656527cca187220d1916634
```

Кандидат был построен на первой строке `data/artifact_cisco_firewall.log` и сохранён в `data/parser_registry.json`.

## Вторая Observation

Файл `data/artifact_cisco_firewall.log`, строка 2:

```text
<132>Feb 12 2023 13:00:30 10.11.200.67 : %ASA-4-106100: access-list CSM_FW_ACL_ denied tcp Outside/182.67.171.242(14015) -> PUB_DMZ/215.75.79.189(22) hit-cnt 1 first hit [0x6921d058, 0x00000000]
```

Длина второй строки: 194 UTF-8 байта.

## Наблюдаемый процесс

1. Агент вызвал `search_grok` и `search_parsers`.
2. `search_parsers` вернул существующий ParserRecord с указанным выше parser_id.
3. Агент вызвал `execute_regex` с сохранённым ParserSpec без изменения структуры.
4. Код вернул полное покрытие второй строки.
5. Structured response содержал `based_on` на существующий parser_id.
6. Код дополнительно выполнил регрессию первой Observation, несмотря на неизменный ParserSpec.
7. Повторное вычисление parser_id дало то же значение.
8. Registry объединил Evidence обеих Observation без создания новой ParserVersion.

## ParserSpec

Использован сохранённый шаблон без изменений:

```json
{
  "kind": "regex",
  "pattern": "(?<full_line><(?<syslog_pri>\\d+)>(?<timestamp>\\w+ \\d+ \\d{4} \\d{2}:\\d{2}:\\d{2}) (?<sysloghost>\\S+) : (?<ciscotag>%\\w+-\\d+-\\d+): (?<msg_prefix>access-list )(?<policy_id>\\S+) (?<action>\\w+) (?<protocol>\\w+) (?<src_interface>\\S+)/(?<src_ip>[\\d.]+)\\((?<src_port>\\d+)\\)(?<arrow> -> )(?<dst_interface>\\S+)/(?<dst_ip>[\\d.]+)\\((?<dst_port>\\d+)\\)(?<hit_prefix> hit-cnt )(?<hit_count>\\d+) (?<interval>first hit|\\d+-second interval)(?<hash_open> \\[)(?<hashcode1>[^\\]]+)(?<hash_sep>, )(?<hashcode2>[^\\]]+)(?<hash_close>\\]))"
}
```

## Результат на второй строке

```json
{
  "outcome": "matched",
  "captured_coverage": {
    "covered_bytes": 194,
    "total_bytes": 194,
    "explained_fraction": 1.0,
    "full_coverage": true
  },
  "residue": []
}
```

## Итоговая связь

```text
parser_id = sha256:b7dd06d6ad619ac1f47e820c684efb3e5b5be0223656527cca187220d1916634
family_id = sha256:b7dd06d6ad619ac1f47e820c684efb3e5b5be0223656527cca187220d1916634
```

`data/parser_registry.json` теперь содержит Evidence для строк 1 и 2 одного файла. ParserSpec не изменился; прежняя запись сохранила прежний `based_on=null` и получила вторую Evidence.

## Интерпретация второй строки

Модель описала запрет TCP-соединения от `182.67.171.242:14015` к `215.75.79.189:22` правилом `CSM_FW_ACL_`.

Как и прежде, интерпретация не является ConfirmedKnowledge. Утверждения о facility, SSH, first hit и hash-полях не проходили отдельную семантическую проверку.

# Детерминированная проверка расширения

Дополнительно использовано синтетическое семейство:

```text
Observation 1: 123
Observation 2: abc
Observation 3: 456
```

## Корневой ParserSpec

```regex
(?P<value>\d+)
```

Он покрывает первую Observation и создаёт корневой ParserRecord.

## Успешное расширение

Новый ParserSpec:

```regex
(?P<value>\w+)
```

с `based_on` корневого parser_id.

Код проверил:

- новую `abc`;
- прежнюю `123`.

Результат:

- новый parser_id;
- прежний family_id;
- based_on корневого кандидата;
- две Evidence в новой записи;
- исходная запись осталась неизменной.

## Неизменное повторное использование

Корневой ParserSpec на `456` получил полное покрытие. В существующий корневой ParserRecord добавлена вторая Evidence без нового parser_id.

## Отклонение регрессии

Кандидат:

```regex
(?P<value>[a-z]+)
```

покрывает `abc`, но не покрывает прежнюю `123`. Код отклонил расширение и не сохранил новый ParserRecord.

После перезагрузки файла проверены сохранение `family_id`, `based_on` и Evidence.

# Анализ

## Что доказано

- Существующий ParserSpec может быть найден по текстовому описанию и переиспользован.
- Одна и та же структура покрыла две реальные ASA-строки с разными IP-адресами.
- Registry накапливает Evidence без изменения ParserSpec.
- Расширение контролируется фактической регрессией прежних Observation.
- Прежние кандидаты остаются доступными и не перезаписываются.

## Что не доказано

- Family пока представлена двумя строками одного `%ASA-4-106100`.
- Не проверены другие ASA message ID, optional-поля и варианты `interval`.
- Нет отдельного holdout и набора known negatives для Family.
- Полное покрытие не подтверждает семантические роли полей.
- `candidate` не означает `validated` или `published`.

## Ограничение регрессии

Для регрессии прежняя RAW должна оставаться доступной через RawRef. Отсутствие или изменение источника сейчас приводит к ошибке чтения. Retention, `raw_expired` и долговременные regression corpora ещё не реализованы.

## Вывод

Incremental Family работает в двух режимах:

```text
Без изменения ParserSpec:
новая Observation → full coverage → новая Evidence в существующем ParserRecord

С расширением ParserSpec:
новая Observation + все прежние Observation → full coverage → новый ParserRecord с based_on
```

Реальная вторая ASA-строка пошла по первому пути. Механизм безопасного расширения дополнительно подтверждён детерминированными проверками.
