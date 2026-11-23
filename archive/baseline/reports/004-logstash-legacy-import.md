# Отчёт 004: подключение Logstash patterns-core legacy

## Цель

Подключить полный официальный набор `logstash-patterns-core/patterns/legacy` к Grok registry, сохранить происхождение и лицензию, проверить совместимость с исполнителем и не скрыть несовместимые определения.

## Источник и фиксация версии

- Репозиторий: [logstash-plugins/logstash-patterns-core](https://github.com/logstash-plugins/logstash-patterns-core).
- Каталог: [patterns/legacy](https://github.com/logstash-plugins/logstash-patterns-core/tree/main/patterns/legacy).
- Commit: [`74a4098582d3331a2b9b18c04d2446f2c0efb648`](https://github.com/logstash-plugins/logstash-patterns-core/commit/74a4098582d3331a2b9b18c04d2446f2c0efb648).
- Лицензия: [Apache License 2.0](https://raw.githubusercontent.com/logstash-plugins/logstash-patterns-core/main/LICENSE).
- SHA-256 скачанного archive: `ed42d3217aac54851f6215f6b6a35a821a31458d7056d3587bf97196d3b508d0`.

В `log_research/assets/logstash_legacy/` сохранены:

- все 22 файла из `patterns/legacy`;
- официальный `LICENSE`;
- `manifest.json` с repository, commit, archive digest и SHA-256 каждого файла.

Официальные pattern files не изменялись.

## Подключение

Добавлен `load_logstash_legacy_patterns()`:

1. читает manifest;
2. проверяет SHA-256 каждого сохранённого файла;
3. разбирает каждую непустую некомментарную строку как `NAME pattern`;
4. обнаруживает конфликтующие одинаковые имена с разным содержимым;
5. создаёт `GrokPattern` с источником `logstash_legacy` и статусом `builtin`.

Официальные определения подключаются по умолчанию в:

- `InMemoryGrokRegistry.with_builtins()`;
- `FileGrokRegistry`;
- `PythonParserExecutor` при отсутствии явно переданного registry.

При совпадении имени с ранее написанным локальным базовым атомом используется официальное определение. Agent-created записи остаются отдельным слоем и не перезаписывают официальные.

## Совместимость движка

Первоначальная проверка через stdlib `re` дала:

```text
Всего:       317
Компилируются: 296
Ошибки:        21
```

Причины включали:

- повторные имена groups в альтернативах;
- Oniguruma-подобные `(?<name>...)`;
- `\h` и другие несовместимые escapes;
- вложенные flags;
- исходные повторные quantifiers.

После перехода компилятора и executor на пакет `regex`:

```text
Всего:       317
Компилируются: 316
Ошибки:        1
```

`regex` добавлен как прямая зависимость проекта; `uv.lock` обновлён. Для regex search/fullmatch установлен timeout 1 секунда. Это не заменяет Production sandbox.

## Несовместимый паттерн

Единственное отклонённое определение:

```text
SHOREWALL
```

Официальная строка содержит повторные конструкции `.?*`, а также ошибку в скобках необязательной `nf_src_port`-группы. `regex` возвращает:

```text
error: multiple repeat at position 1180
```

Паттерн загружен и виден в registry, но при компиляции получает `invalid_spec`. Официальный файл специально не исправлялся, чтобы не смешивать исходную версию и локальные изменения. Для использования потребуется отдельный compatibility override с собственной версией и проверками.

## Проверки

### Полная загрузка и компиляция

```text
Official loaded:      317
Official compiled:    316
Official incompatible: SHOREWALL
```

Проверка выполняла `RegexGrokCompiler.compile()` для каждого определения, включая рекурсивное разворачивание вложенных `%{...}`-ссылок.

### Registry

После добавления ранее зарегистрированного агентом `CISCO_ASA_MSGID`:

```text
Всего доступно в FileGrokRegistry: 318
```

Проверено наличие ранее отсутствовавших `DATA` и `TIME`, а также сохранение agent-created паттерна.

### Исполнение официального Cisco pattern

На реальном payload:

```text
access-list CSM_FW_ACL_ denied tcp Outside/131.9.85.43(14015) -> PUB_DMZ/191.189.210.52(22) hit-cnt 1 first hit [0x6921d058, 0x00000000]
```

выполнен ParserSpec:

```text
%{CISCOFW106100}
```

Результат:

```text
outcome  = matched
captures = 13
```

Извлечены, среди прочего, ACL, действие, протокол, интерфейсы, IP, порты, hit count, interval и hash values. Это подтверждает совместимость и исполнение конкретного официального паттерна, но не полноту captures coverage или семантическую правильность всех полей.

### Timeout

Таймаут установлен в коде. Проверочный catastrophic-кандидат `(a+)+$` на 41 байте завершился `no_match` до срабатывания таймаута; отдельный факт срабатывания timeout в этой проверке не продемонстрирован.

## Итог

Подключены и доступны для поиска все 317 официальных legacy-определений. Исполняемыми подтверждены 316; единственный `SHOREWALL` явно отмечен несовместимым. Источник, commit, лицензия и digests зафиксированы. Agent-created registry сохраняется отдельно от официального набора.

Полная загрузка каталога не означает корректность каждого паттерна для текущих данных, полное покрытие RAW или готовность к Production.
