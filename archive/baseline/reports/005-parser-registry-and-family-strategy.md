# Отчёт 005: ParserRegistry и стратегия формирования Family

## Часть 1. Реализованный ParserRegistry

### Цель

Сохранять созданные агентом ParserSpec между запусками вместе с двумя разными описаниями:

- `interpretation` — что, по мнению модели, произошло в событии;
- `parser_description` — как устроен ParserSpec: форматы, captures, разделители и вариативные части.

По этим описаниям должен работать простой файловый текстовый поиск. Embeddings, векторная БД и семантический поиск не используются.

### Контракт

`ParserRecord` содержит:

```text
parser_id          = sha256(canonical ParserSpec)
version            = 1
status             = candidate
spec               = рекурсивный ParserSpec
parser_description = описание синтаксической структуры
interpretation     = описание события
evidence           = Observation + RawRef + ParserExecution
```

`RegisterParser` принимает только результат:

```text
matched + full_coverage=true
```

Повтор одной Observation не создаёт дубликат Evidence. Новая Observation добавляется к уже существующему ParserRecord. Официальный Grok registry и agent-created Grok сохраняются отдельно в `data/grok_registry.json`.

### Поиск

Реализованы:

```text
FileParserRegistry.search(query)
search_parsers(query) — tool агента
```

Текст запроса сопоставляется с:

- `parser_description`;
- `interpretation`;
- `ParserSpec.kind`;
- `ParserSpec.pattern`;
- `parser_id`.

Это lexical search по JSON-записям. Он не обнаруживает смысловое сходство без общих слов и не является доказательством совпадения Family.

## Реальный прогон

### Вход

Файл `data/artifact_cisco_firewall.log`, строка 1:

```text
<132>Feb 12 2023 13:00:30 10.11.200.67 : %ASA-4-106100: access-list CSM_FW_ACL_ denied tcp Outside/131.9.85.43(14015) -> PUB_DMZ/191.189.210.52(22) hit-cnt 1 first hit [0x6921d058, 0x00000000]
```

### Начальное состояние

ParserRegistry был пуст. Вызов агента:

```text
search_parsers("Cisco ASA access-list denied tcp hit-cnt firewall log")
```

вернул ноль записей.

### Финальный ParserSpec

```json
{
  "kind": "regex",
  "pattern": "(?<full_line><(?<syslog_pri>\\d+)>(?<timestamp>\\w+ \\d+ \\d{4} \\d{2}:\\d{2}:\\d{2}) (?<sysloghost>\\S+) : (?<ciscotag>%\\w+-\\d+-\\d+): (?<msg_prefix>access-list )(?<policy_id>\\S+) (?<action>\\w+) (?<protocol>\\w+) (?<src_interface>\\S+)/(?<src_ip>[\\d.]+)\\((?<src_port>\\d+)\\)(?<arrow> -> )(?<dst_interface>\\S+)/(?<dst_ip>[\\d.]+)\\((?<dst_port>\\d+)\\)(?<hit_prefix> hit-cnt )(?<hit_count>\\d+) (?<interval>first hit|\\d+-second interval)(?<hash_open> \\[)(?<hashcode1>[^\\]]+)(?<hash_sep>, )(?<hashcode2>[^\\]]+)(?<hash_close>\\]))"
}
```

### Результат исполнения

```json
{
  "outcome": "matched",
  "captured_coverage": {
    "covered_bytes": 192,
    "total_bytes": 192,
    "explained_fraction": 1.0,
    "full_coverage": true
  },
  "residue": []
}
```

### Сохранённый идентификатор

```text
sha256:b7dd06d6ad619ac1f47e820c684efb3e5b5be0223656527cca187220d1916634
```

Запись находится в `data/parser_registry.json`.

### Интерпретация модели

Модель описала событие как запрет TCP-соединения Cisco ASA от `131.9.85.43:14015` к `191.189.210.52:22` правилом `CSM_FW_ACL_`.

Интерпретация является предложением модели, а не подтверждённым знанием. В ней также присутствуют непроверенные утверждения о facility, SSH, first hit и назначении hash-полей. Такие утверждения не должны автоматически становиться ConfirmedKnowledge.

### Описание ParserSpec

Модель записала структуру:

```text
<PRI>TIMESTAMP HOST : %FACILITY-SEVERITY-MNEMONIC:
access-list POLICY_ID ACTION PROTOCOL
SRC_IFACE/SRC_IP(SRC_PORT) -> DST_IFACE/DST_IP(DST_PORT)
hit-cnt N INTERVAL [HASH1, HASH2]
```

и перечислила captures, литералы и wrapping `full_line` capture.

### Проверки

- сохранение и повторная загрузка файла;
- поиск по `Cisco ASA access-list denied`;
- поиск по описанию ParserSpec;
- повторное исполнение сохранённого ParserSpec;
- идемпотентность регистрации;
- отсутствие дубликатов Evidence;
- отклонение частичного кандидата;
- сохранение `full_coverage` Evidence после перезагрузки.

# Часть 2. Формирование Family

## Исходное свойство системы

ParserRecord уже связан с исходной Observation через Evidence. Поэтому известно:

- на какой строке кандидат был построен;
- какой ParserSpec был исполнен;
- какие captures, spans, coverage и residue были получены.

Это позволяет развивать парсер инкрементально, а не собирать Family заранее.

## Подход 1: incremental Family через существующий ParserRegistry

### Первое сообщение

1. Агент строит ParserSpec.
2. Код проверяет полное покрытие.
3. ParserRecord сохраняется с первой Evidence.
4. Первичная область применимости кандидата — одна проверенная Observation.

### Следующее сообщение

1. Агент простым языком описывает новое событие и наблюдаемую структуру.
2. `search_parsers` по описаниям находит возможные существующие ParserRecord.
3. Найденный ParserSpec исполняется на новой Observation.

Возможны два исхода.

#### Существующий ParserSpec полностью покрывает новую строку

```text
matched + full_coverage=true
```

Код добавляет Evidence к существующему ParserRecord. ParserSpec не меняется. Расширяется только фактически проверенная область применимости.

#### Существующий ParserSpec не покрывает новую строку

Агент предлагает новый вариант ParserSpec, рассчитанный на новую и прежнюю структуры. Код обязательно выполняет регрессию:

```text
новый ParserSpec
  → новая Observation: full_coverage=true
  → каждая прежняя Evidence Observation: matched + full_coverage=true
```

Если хотя бы одна прежняя строка сломалась, расширение отклоняется либо создаётся отдельный кандидат.

### Неизменяемость прежнего результата

Прежний ParserSpec не должен перезаписываться. Для этого в следующем изменении потребуются:

- `based_on` со ссылкой на прежний ParserVersion;
- новый `parser_id` для нового содержимого;
- новая версия/revision связи;
- отдельные Evidence регрессии;
- сохранение прежнего ParserRecord.

Текущий `version=1` и content-addressed ID не реализуют цепочку `based_on`; это следующий необходимый контракт для incremental Family.

### Ограничение описания

Одинаковое описание события — только основание найти кандидата. Одинаковый смысл не доказывает одинаковый синтаксис, а похожий синтаксис не доказывает одинаковый Source или Event.

Фактическое расширение области применимости определяется кодовым исполнением и регрессией, не словами модели.

## Подход 2: Drain3 или аналогичная кластеризация

Drain3 может предварительно группировать строки по повторяющимся токенам и маскировать переменные части. Его полезно применять для:

- быстрого поиска возможных Population;
- уменьшения числа обращений к LLM;
- выбора репрезентативных примеров;
- обнаружения редких структурных вариантов.

Но Drain3 не должен:

- подтверждать Family;
- выбирать Production parser;
- объединять группы без проверки ParserSpec;
- считать совпадение шаблона доказательством смысла.

Архитектурно это необязательный адаптер `FamilyClusterer`, возвращающий только группы-кандидаты. Дальше каждая группа проходит обычный цикл ParserSpec и Evidence.

## Рекомендация

Основным сделать **incremental подход через ParserRegistry и регрессию прежних Observation**:

```text
описание → поиск кандидата → исполнение → при необходимости новый ParserSpec → регрессия → новая Evidence
```

Drain3 добавлять позже как ускоритель предварительной группировки, если ручной или lexical search станет узким местом. Доверие всегда остаётся у детерминированного валидатора.

## Итог

ParserRegistry уже даёт необходимую основу: неизменяемый ParserSpec, описания для текстового поиска и исходные Evidence. Следующий шаг — не массовая кластеризация, а проверка второй Observation через существующий кандидат и реализация безопасного расширения с регрессией и `based_on`.
