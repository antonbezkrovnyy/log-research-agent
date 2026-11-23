# Отчёт 014: quality recheck и остановка текущего пути

## Решение

По решению владельца текущая линия работы остановлена. Далее по этому пути не идём. Активных фоновых процессов нет. Новые LLM-прогоны и изменения кода после этого отчёта не выполняются.

Документ фиксирует фактический результат recheck и причины, по которым его нельзя принять как готовый набор парсеров.

## Что запускалось

Чистый recheck четырёх проблемных файлов:

- `artifact_cisco_firewall.log`;
- `artifact_edr_av.log`;
- `artifact_juniper.log`;
- `artifact_paloalto.log`.

Использовался новый `quality-recheck-v1` Registry, чтобы старый negative corpus не влиял на построение кандидатов.

Процесс стартовал до последних content probes, skeleton dedup и subset resolution. Поэтому сам прогон является baseline. Последующий offline-анализ использовал уже обновлённые проверки.

## Операционный результат

### Полностью завершённые файлы

| Файл | Результат | Время |
|---|---:|---:|
| Cisco | 1763/1763 | 677,5 с |
| EDR/AV | 2129/2129 | 1706,8 с |
| Juniper | 26/26 | 4,8 с |
| **Итого** | **3918/3918** | — |

Для них checkpoint показывает:

```text
unknown=0, ambiguous=0, error=0
```

### Palo Alto

- Сохранён ParserSpec с 916 Evidence для `TRAFFIC`.
- Оставались 84 строки `THREAT`.
- Во время исследования THREAT возникли повторные network timeout.
- Фоновый процесс был потерян.
- Checkpoint за файл не создан.
- Финальный `data/quality_recheck_result.json` отсутствует.

Registry на момент остановки:

```text
13 ParserRecord
10 Family
```

## Что получилось хорошо

### 1. Основные форматы получили более полный structural parsing

Новые кандидаты используют:

- native CSV для Palo Alto и Symantec;
- `capture_roles` для значений и структурных литералов;
- wildcard roles для CSV columns/delimiters;
- отсутствие явного `remaining_fields=.*` у нового Palo Alto кандидата.

Это лучше прежнего варианта, где остаток просто скрывался в одном поле.

### 2. Несколько форматов действительно покрыты

Cisco, EDR и Juniper прошли полный файловый checkpoint. Это подтверждает техническую применимость Discovery на них.

### 3. Content probes обнаруживают скрытую структуру

При offline-анализе probes находят:

- CSV внутри captures;
- KV внутри CEF extension;
- key:value и CSV внутри Symantec body;
- структуру даже в значениях, которые модель объявила `value`.

### 4. Есть кросс-файловый reuse по Evidence

Один ParserRecord содержит Evidence из EDR и Juniper:

```text
EDR     54
Juniper 26
Итого   80
```

Однако последующий replay показал, что этот кандидат чрезмерно обобщён. Поэтому сам факт общей Evidence не засчитывается как доказанное полезное reuse.

## Главная проблема recheck: catch-all вместо Family

### Palo Alto CSV ParserSpec

ParserRecord `c594fc6936231…` имеет собственную Evidence только из Palo Alto:

```text
916 Observation
```

Но независимый replay покрыл:

```text
1942 Observation с quality.complete=true
```

Его anchors при replay:

```text
IPSSI                  4
MAC                  943
CSV:TRAFFIC:105      171
CSV:TRAFFIC:115      745
null                  53
RT_FLOW               26
```

То есть CSV ParserSpec, построенный для Palo Alto, также подходит к IPSSI, Symantec, Juniper и другим syslog-записям. Причина видна в spec: syslog envelope допускает произвольный host, а CSV принимает произвольный payload. Нет достаточного selector по `record_type` и схеме.

Это не доказанное обобщение Family, а catch-all.

### Symantec CSV ParserSpec

ParserRecord `d441cef56441e…` имеет 80 Evidence, но replay покрыл 1026 Observation, включая:

```text
IPSSI
MAC
RT_FLOW
другие None-anchors
```

Его envelope допускает разные app tags и hosts, а CSV принимает переменное число произвольных позиций. Это тоже чрезмерное обобщение.

### CEF overlap

Общий и специальный CEF ParserSpec пересекаются на 875 строках. Такая пара может разрешаться как `specific ⊂ generic`, но только после полного quality/negative-check контура.

## Сводная offline-аналитика

В Registry присутствуют 4834 уникальные Observation: 3918 из завершённых файлов и 916 из частичного Palo Alto.

Для последних revisions 10 Family:

```text
unique Observation                    4834
union quality covered                 4833
без качественного совпадения             1
с одним совпадением                   2932
с несколькими совпадениями            1901
```

Доля Observation с несколькими совпадениями: **39,3%**.

Найдено шесть пересекающихся пар. Наиболее значимые:

| Left | Right | Пересечение |
|---|---|---:|
| Palo Alto CSV `c594…` | Symantec CSV `d441…` | 1026 |
| Symantec `99303…` | Palo Alto CSV `c594…` | 943 |
| Symantec `99303…` | Symantec CSV `d441…` | 943 |
| CEF `03360…` | CEF `306d8…` | 875 |

Эти цифры нельзя интерпретировать как покрытие качественного Production Registry. Это показатель того, что selector и Family policy всё ещё допускают нежелательные совпадения.

## Что показал текущий путь

### Технически возможно

- строить точные ParserSpec;
- получать RAW spans и Evidence;
- использовать native CSV/CEF;
- описывать value captures;
- вычислять overlaps и opaque/structured issues;
- воспроизводить результаты кодом.

### Практически не достигнуто

- быстрый и надёжный сквозной прогон;
- стабильная декомпозиция Family на смешанном корпусе;
- отсутствие catch-all;
- управляемый набор активных revisions;
- Production-ready Parser Registry;
- финальный набор для всех файлов.

### Главный неразрешённый дефект

ParserSpec недостаточно ограничивает свою область применимости. Даже при идеальном разборе целевого формата он может подходить к другим структурам.

Следовательно, одних `capture_roles`, `full_coverage` и SemanticProfile недостаточно. Нужны отдельные структурные selectors/matchers, cross-anchor negatives и publish-gate. Их добавление означало бы новый этап архитектуры, а не быструю доработку текущего прогона.

## Почему останавливаемся

- Время исследования несоразмерно: только EDR занял около 28 минут.
- Сеть и фоновое выполнение несколько раз прерывали прогон.
- Исправление локальных дефектов не устранило общий класс catch-all.
- Стоимость дальнейшего движения превышает ценность продолжения текущего MVP-пути.
- Владелец явно принял решение остановиться.

Все артефакты сохраняются для будущего анализа или другого подхода. Они не рассматриваются как Production-ready.

## Артефакты

- `data/quality_recheck_progress.json` — завершённые файлы и checkpoints;
- `data/quality_recheck_parser_registry.json` — текущий research Registry;
- `data/quality_recheck_grok_registry.json` — Grok candidates;
- `data/quality_recheck_events.log` — ход прогона и network errors;
- `data/quality_recheck_analysis.json` — независимый replay, overlaps, anchors и quality issues;
- `data/all_files_gate_checks.json` — более ранние offline gates, content probes, skeleton и subset checks;
- `reports/013-offline-quality-hardening.md` — предыдущий этап исправлений.

## Итог

Текущий путь дал полезный исследовательский инструментарий и отрицательный корпус, но не завершённый набор парсеров.

**Работа по этому пути остановлена. Активных процессов нет. Далее без нового решения владельца не продолжаем.**
