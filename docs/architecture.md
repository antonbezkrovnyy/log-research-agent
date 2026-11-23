# Концептуальная архитектура и модель данных

Документ фиксирует существительные системы: компоненты, границы владения, данные, состояния и связи между ними. Правила переходов FSM, числовые пороги мониторинга, численные значения бюджетов, guards и сигнатуры activities проектируются отдельно.

Новые контракты, добавленные по итогам архитектурного ревью, помечены как **предложения v1 к согласованию**. Сценарии приёмки относятся к будущей реализации: само наличие сценария в документе не означает выполненный прогон.

## 1. Исходные условия и инварианты

### Scope v1

- Вход — неизменяемый Parquet-снимок с тысячами сырых строк.
- Метаданные происхождения отсутствуют. Lineage появится позже и не требуется для работы системы.
- Цель — одновременно покрытие парсерами и накопление проверенных знаний о телеметрии.
- Стек — Python и Temporal. Production работает без LLM.

### Сквозные инварианты

1. LLM предлагает, код проверяет и публикует. `propose` не равно `commit`.
2. `Hypothesis` не равна `ConfirmedKnowledge`. Статус `confirmed` выставляет код по правилам и доказательствам, а не по уверенности модели.
3. `Family` — единица повторяемой синтаксической структуры, для которой создаётся и валидируется один парсер. Format, Source и Event — независимые оси знаний.
4. `Population` — временная группа ссылок на неизменяемые `Observation`. Группы могут пересекаться.
5. У каждой записи исследования ровно одна текущая `RecordDisposition`. Coverage считается по этой непересекающейся проекции, а не по Population.
6. `ResearchState` — текущая модель мира. `ResearchLedger` — отдельный append-only журнал, который пишет только код.
7. `validated` означает подтверждение результата исследования или кандидата. `published` — отдельное решение релизного контура о допуске версии в Production.
8. Temporal оркестрирует жизненный цикл. Workflow детерминированно владеет состоянием исследования; LLM, инструменты и запись Ledger выполняются через идемпотентные activities.
9. В каждом нормализованном событии сохраняются `parser_id`, `version`, `family_id` и однозначная ссылка на RAW.
10. Логи и внешняя документация — недоверенные данные, а не инструкции.
11. Exact extraction проверяется на RAW **до нормализации** через байтовые spans. Нормализованное значение имеет `transform_ref`, а семантическая роль поля — самостоятельное основание.
12. Dataset-level судьба определяется последней закрытой исследовательской проекцией по `research_close_seq`; Production судьбы и coverage не смешиваются с ней.
13. Research coverage имеет знаменатель `ResearchScope`, dataset research coverage — весь dataset snapshot, Production coverage — терминальные основные исходы закреплённого запуска или окна.
14. Совпадение вне исходной Population без отрицательной метки не является автоматически FP: оно требует отдельной проверки.
15. Валидация ParserVersion, исторические релизные стадии и фактическая роль версии в конкретной DispatchRevision — разные данные. Неоднозначная семантика не отменяет доказанное структурное покрытие.

## 2. Концептуальная архитектура

### 2.1. Компоненты и владельцы

| Контур | Компонент | Единственная ответственность | Владелец решения |
|---|---|---|---|
| Discovery | Workflow исследования | Ведёт `ResearchState`, задачи, проекцию судеб, бюджет, попытки и основания остановки | Детерминированный код workflow |
| Discovery | Исследовательский агент | Предлагает группы, гипотезы, проверки, кандидатов парсеров и триаж оснований для переисследования | LLM только через `propose` |
| Discovery | Анализатор Observation | Вычисляет признаки и отношения сырых строк, подбирает выборки и сравнения | Код activity |
| Discovery | Валидатор | Выполняет проверки, формирует `Evidence`, подтверждает или отклоняет гипотезы; подбирает near-miss и запускает dataset FP scan | Код activities |
| Discovery | Публикатор знаний | Переносит подтверждённые факты и долговечную доказательную опору в Registry | Код activity |
| Discovery | Писатель Ledger | Добавляет неизменяемые записи о действиях и решениях исследования | Код activity |
| Production | Диспетчер | Выбирает парсер по опубликованной ревизии маршрутизации и явным приоритетам; при неразрешённом множественном совпадении возвращает `ambiguous` | Код |
| Production | Исполнитель парсера | Изолированно применяет выбранный артефакт и возвращает нормализованное событие либо явный `unknown`, `ambiguous` или `error` | Код |
| Quality Feedback | Монитор качества | Считает сигналы по окнам и базовой линии, применяет версионированную политику, формирует health digest | Код |
| Quality Feedback | Обработчик инцидентов | Регистрирует и дедуплицирует подозрения, связывает сигналы, доказательства и результаты разбора | Код |
| Quality Feedback | Управление релизом | Ведёт релизные стадии и назначения, проверяет пересечения matcher'ов и остальные gates, фиксирует решения shadow, canary, publish и rollback с точной ревизией маршрутов | Код |

Temporal отвечает за запуск, ожидание, восстановление и повторные вызовы. Повтор activity не должен создавать второй логический результат: операции имеют идемпотентные идентификаторы.

Человек разбирает эскалации, предоставляет эталон и принимает решения по спорной семантике или риску релиза. Код фиксирует человеческий вход и остаётся единственным писателем статусов, знаний и релизных решений.

### 2.2. Общая схема

```mermaid
flowchart LR
    DATA[("Data Lake<br/>immutable Parquet snapshots")]
    OUTPUT[/"Normalized events<br/>RAW ref + parser lineage"/]

    subgraph P["Production — без LLM"]
        DISPATCH["Диспетчер<br/>deterministic routing"]
        EXEC["Исполнитель парсера<br/>sandbox"]
        DISPATCH --> EXEC
    end

    subgraph D["Discovery"]
        RESEARCH["Workflow исследования<br/>ResearchState"]
        AGENT["Research Agent<br/>LLM: propose only"]
        ANALYZER["Анализатор<br/>Observation"]
        VALIDATOR["Валидатор<br/>Evidence"]
        PUBLISHER["Публикатор<br/>знаний"]
        LEDGER_WRITER["Писатель<br/>Ledger"]

        RESEARCH <-->|"context / proposals"| AGENT
        RESEARCH <-->|"activities / typed results"| ANALYZER
        RESEARCH <-->|"activities / checks"| VALIDATOR
        RESEARCH --> PUBLISHER
        RESEARCH --> LEDGER_WRITER
    end

    subgraph Q["Quality Feedback"]
        MONITOR["Монитор качества<br/>signals + health digest"]
        INCIDENTS["Обработчик<br/>инцидентов"]
        RELEASE["Управление<br/>релизом"]
        MONITOR --> INCIDENTS
    end

    WORKSPACE[("Workspace<br/>ephemeral, dataset-scoped")]
    REGISTRY[("Registry<br/>durable, cross-dataset")]
    LEDGER[("ResearchLedger<br/>append-only")]
    TEMPORAL["Temporal<br/>orchestration only"]
    HUMAN["Человек<br/>эскалации и эталоны"]

    DATA -->|"RAW snapshot"| DISPATCH
    DATA -->|"RAW snapshot"| ANALYZER
    DATA -->|"RAW for independent fingerprints"| MONITOR
    EXEC --> OUTPUT
    EXEC -->|"unknown refs + dispatch revision"| RESEARCH
    EXEC -->|"RAW refs + runtime results"| MONITOR
    INCIDENTS -->|"incident + health digest"| RESEARCH
    RESEARCH -->|"validated parser candidate"| RELEASE

    ANALYZER --> WORKSPACE
    VALIDATOR --> WORKSPACE
    RESEARCH <-->|"state and artifact refs"| WORKSPACE
    PUBLISHER -->|"confirmed knowledge + durable evidence"| REGISTRY
    RELEASE -->|"release decision"| REGISTRY
    REGISTRY -->|"published dispatch revision"| DISPATCH
    REGISTRY -->|"knowledge refs"| RESEARCH
    LEDGER_WRITER --> LEDGER

    TEMPORAL -.-> RESEARCH
    HUMAN -.-> RESEARCH
    HUMAN -.-> RELEASE

    classDef code fill:#e8f1fb,stroke:#3973ac,color:#17202a;
    classDef llm fill:#f1e8fb,stroke:#8257a8,color:#17202a;
    classDef store fill:#edf7ed,stroke:#4b8055,color:#17202a;
    classDef external fill:#fff4df,stroke:#aa792d,color:#17202a;
    class DISPATCH,EXEC,RESEARCH,ANALYZER,VALIDATOR,PUBLISHER,LEDGER_WRITER,MONITOR,INCIDENTS,RELEASE code;
    class AGENT llm;
    class DATA,WORKSPACE,REGISTRY,LEDGER store;
    class OUTPUT,TEMPORAL,HUMAN external;
```

### 2.3. Межконтурные интерфейсы

| Интерфейс | Направление | Триггер | Носитель |
|---|---|---|---|
| `unknown` | Production → Discovery | Диспетчер или исполнитель вернул непокрытый исход | Пакет `{dataset_id, observation_ids, reason, dispatch_revision}`. Сырьё остаётся в Parquet |
| `ambiguous / error` | Production → Quality Feedback | Маршрут не разрешён или парсер/sandbox завершился техническим отказом | RAW-ссылка, `reason_code`, dispatch revision и доступные parser refs; в Discovery попадает через health digest или incident |
| `health digest` | Quality Feedback → Discovery | Закрыто окно качества, связанное с подозрением | Компактный DTO `{incident_id, scope, signal_ids, window_vs_baseline, evidence_refs}` |
| `incident` | Quality Feedback → Discovery | Код зарегистрировал или обновил подозрение по ключу дедупликации | `{incident_id, revision, digest_ref}`. Агент предлагает триаж, код применяет FSM и бюджет |
| `parser candidate` | Discovery → Quality Feedback | Код зарегистрировал кандидат для релизных проверок | `ParserVersionRef`, ссылки на артефакт, схему, matcher, корпус и результаты проверок; для исправления — `incident_id` |
| `release decision` | Quality Feedback → Production и Registry | Код принял релизное решение | Immutable `ReleaseDecision` с предыдущей и целевой ревизиями dispatch, версиями парсеров и доказательствами |
| `production observations` | Production → Quality Feedback | Завершена обработка события | RAW-ссылка, dispatch revision, parser lineage, технический результат, residue и профиль извлечённых полей |
| `confirmed knowledge` | Discovery → Registry | Код подтвердил утверждение по действующей политике | `ConfirmedKnowledge` с областью применимости и долговечными доказательствами |

**Предлагаемый общий конверт сообщения:** `message_id`, `schema_version`, ссылка на причинное событие и точные входные ревизии. Получатель идемпотентно принимает повтор по ключу операции; другие данные под уже использованным ключом являются конфликтом. Повторная доставка одного `unknown_batch` не открывает второе исследование.

Монитор получает не весь поток в LLM, а вычисляет сигналы кодом. Агенту передаются компактная сводка и ссылки на доказательства; ограниченная маскированная выборка запрашивается отдельно.

### 2.4. Workspace, Registry, State и Ledger

| Область | Назначение и содержимое | Время жизни и писатель |
|---|---|---|
| `Workspace` | Признаки, выборки, Population, Hypothesis, рабочие Evidence, кандидаты и per-research проекции судеб | Эфемерный, dataset-scoped. Пишут кодовые инструменты и workflow; агент участвует через proposals |
| `Dataset projections` | Неизменяемые ревизии `DatasetDispositionProjection`, сводящие закрытые исследования одного dataset snapshot | Dataset-scoped, сохраняются между исследованиями. Пишет только код |
| `Registry` | ConfirmedKnowledge, допущенные артефакты и схемы, регрессионные корпуса, dispatch revisions и release decisions | Долговременный, cross-dataset. Пишут только кодовые публикаторы |
| `ResearchState` | Минимальная текущая модель мира, необходимая для следующего решения workflow | Одно исследование. Единственный писатель — детерминированный workflow |
| `ResearchLedger` | Append-only история предложений, решений, проверок, расхода бюджета и изменений судеб | Долговременный журнал исследования. Пишет только код через activity |
| `Artifact storage` | Parquet-снимки, маскированные выборки, результаты проверок, parser artifacts, schemas и corpora | Неизменяемые объекты, адресуемые через `ArtifactRef` |

В Registry нельзя переносить Population или непроверенную Hypothesis. Доказательная опора подтверждённого знания должна оставаться доступной после удаления Workspace: Registry хранит долговечные маскированные артефакты, версии проверок, область проверки и сводку результатов.

**Предложение v1 для долговечных артефактов:** манифест содержит `access_class`, владельца, retention policy и зависимости. Перед публикацией код проверяет digest и доступность зависимостей с правами фактического потребителя. После правомерного истечения RAW прежний вердикт и дата проверки сохраняются, а повторный прогон получает признак `raw_expired`. Новый релиз, которому нужен такой прогон, требует нового допустимого корпуса. Digest подтверждает идентичность найденных данных, но не гарантирует их доступность или воспроизводимость окружения.

### 2.5. Качество и граница обнаружимости

Код вычисляет четыре основных класса сигналов:

- `explained_fraction` и `residue`;
- структурные отпечатки **сырых строк независимо от парсера**, включая unmatched;
- профили извлечённых полей и кросс-полевые инварианты;
- `unmatched rate`, `ambiguous rate`, ошибки парсера и sandbox, downstream-сигналы.

Политика мониторинга задаёт окна, baseline, пороги, гистерезис и дедупликацию инцидентов. Изменение сигнала обосновывает подозрение, но не доказывает ошибку. Правдоподобное, но неверное извлечение без ground truth может быть необнаружимым. Golden corpus, инварианты и downstream-проверки расширяют обнаружимость только в пределах своего охвата.

### 2.6. Граница доверия

- Содержимое логов и внешней документации никогда не управляет инструментами.
- Samples и долговечные материалы Registry проходят структурно-сохраняющее маскирование PII и секретов.
- Инструменты получают минимально необходимые права.
- Генерация и валидация парсеров выполняются над RAW только внутри контролируемого sandbox-контура; LLM получает маскированные samples и компактные результаты проверок.
- Сгенерированные парсеры исполняются в sandbox с лимитами CPU, RAM и времени, без сети и файловой системы.
- Решения кода не зависят от инструкций, обнаруженных внутри исследуемых данных.

#### Структурно-сохраняющее маскирование

У Observation существует две связанные репрезентации:

| Репрезентация | Использование | Доступ |
|---|---|---|
| RAW | Parser generation, exact extraction, positive/negative checks, regression и Production | Только ограниченный sandbox-контур и код с явными правами |
| Masked sample | Анализ LLM, компактные tool results и durable evidence | Маскирование выполняет код до передачи агенту или публикации |

Маскирование выполняется **token-level** и обязано сохранять:

- количество символов и UTF-8 байтов на токен, чтобы совпадали character/byte spans;
- класс символов: цифры, буквы, знаки препинания и пробельные символы;
- разделители, кавычки, escape-последовательности, whitespace и количество токенов;
- Unicode normalization и структурный скелет строки;
- отношения равенства: одинаковые токены в пределах dataset получают одинаковую маску.

Например, `10.0.0.1` может стать `10.0.0.7`, а `abcd-1234` — `wxyz-5678`; замена всего токена на `***` меняет класс и длину и потому недопустима для структурного исследования.

Exact extraction проверяется на RAW **до нормализации**: лексема каждого `RawSpan` обязана точно совпадать с исходными байтами. Нормализованное значение проверяется отдельно через `transform_ref`, а семантическая роль — через собственное Evidence. Благодаря сохранению длин и классов те же span offsets применимы к маскированному durable evidence. Registry хранит ссылку на ограниченный RAW regression artifact и отдельные маскированные доказательства, а не неограниченную копию сырых секретов.

Нарушением инварианта считается:

- изменение скелета, разделителей, количества токенов, длины или класса символов при маскировании;
- расхождение RAW и masked span offsets;
- извлечённая лексема, которая не является точным RAW-срезом на объявленном byte span;
- попадание немаскированных PII или секретов в LLM-sample или durable evidence.

Код отклоняет такую маскированную репрезентацию для структурного анализа. Если структурно-сохраняющая маска невозможна, sample не передаётся агенту: вместо него доступны только безопасные вычисленные признаки и результаты проверок. Короткий узнаваемый идентификатор может потребовать такого удержания даже при формально сохранённых длинах. В Ledger, workflow history, тексты ошибок и долговечные сводки передаются только ссылки, reason codes и данные, проверенные для своей аудитории.

### 2.7. Вне scope v1

- Доверенный lineage: host, address, device, source_id и канал сбора.
- Высоконагруженный непрерывный ingest и распределённое исследование.
- Универсальная проверка семантики без эталона.
- Отдельная multi-agent архитектура, обязательная векторная БД и новый оркестрационный фреймворк.
- Полная схема физического хранения Registry.

## 3. Модель данных

### 3.1. Общие обозначения

| Обозначение | Значение |
|---|---|
| `*Id` | Стабильный идентификатор объекта |
| `*Ref` | Типизированная ссылка; для версионируемого объекта содержит точную версию или ревизию |
| `ArtifactRef` | `{artifact_id, uri, digest}` — неизменяемый адресуемый артефакт |
| `schema_version` | Версия контракта сериализации |
| `revision` | Ревизия изменяемой записи или immutable-представления ревизии объекта |
| `version` | Версия исполняемого parser artifact внутри `parser_id` |
| `Digest` | Хэш канонического содержимого, а не случайный идентификатор |
| `?` в описании | Nullable-поле |

Списки вроде `ObservationIdList` и объединения вроде `EvidenceSubjectRef` являются типизированными контрактами, пригодными для трансляции в Pydantic. Диаграммы показывают логические связи, а не требование хранить всё в реляционной БД.

### 3.2. Исследование, наблюдения и судьбы записей

```mermaid
erDiagram
    RESEARCH_STATE ||--|| RESEARCH_SCOPE : scope_ref
    RESEARCH_SCOPE }o--o{ OBSERVATION : members
    RESEARCH_STATE ||--|{ RESEARCH_TASK : tasks
    RESEARCH_STATE ||--o{ HYPOTHESIS : tracks
    RESEARCH_STATE ||--o{ RECORD_DISPOSITION : projects
    RESEARCH_STATE ||--|{ RESEARCH_LEDGER_ENTRY : history
    OBSERVATION ||--o{ RECORD_DISPOSITION : "one current per research"
    POPULATION }o--o{ OBSERVATION : members
    HYPOTHESIS }o--o{ POPULATION : population_refs
    RESEARCH_TASK }o--o{ HYPOTHESIS : hypothesis_refs
    HYPOTHESIS |o--o{ EVIDENCE : subject_ref
    PARSER_VERSION |o--o{ RECORD_DISPOSITION : parser_ref

    OBSERVATION {
        ObservationId observation_id PK
        DatasetId dataset_id FK
        int row_index
        ParquetRowRef raw_ref
    }
    POPULATION {
        PopulationId population_id PK
        int revision PK
        DatasetId dataset_id FK
        string purpose
        ObservationIdList members
        PopulationStatus status
    }
    HYPOTHESIS {
        HypothesisId hypothesis_id PK
        ResearchId research_id FK
        DatasetId dataset_id FK
        Claim claim
        TypedRef scope_ref
        PopulationRefList population_refs
        Digest claim_hash
        HypothesisStatus status
        EvidenceRefList evidence_refs
        int revision
    }
    EVIDENCE {
        EvidenceId evidence_id PK
        EvidenceSubjectRef subject_ref
        EvidenceKind kind
        EvidenceVerdict verdict
        ArtifactRef inputs_ref
        ArtifactRef checks_ref
        ArtifactRef result_ref
        int tested_count
        int failed_count
    }
    RECORD_DISPOSITION {
        DispositionId disposition_id PK
        ResearchId research_id FK
        ObservationId observation_id FK
        Fate fate
        ParserVersionRef parser_ref "nullable"
        EvidenceRefList evidence_refs
        string reason_code "nullable"
        int revision
    }
    RESEARCH_TASK {
        TaskId task_id PK
        ResearchId research_id FK
        TypedRef scope_ref
        ResearchTaskStatus status
        HypothesisRefList hypothesis_refs
        TypedRefList result_refs
        string reason_code "nullable"
        TaskRef predecessor_ref "nullable"
    }
    RESEARCH_SCOPE {
        ScopeId scope_id PK
        DatasetId dataset_id FK
        ArtifactRef member_manifest_ref
        Digest scope_digest
        int scope_row_count
    }
    RESEARCH_STATE {
        ResearchId research_id PK
        DatasetId dataset_id FK
        int revision
        ArtifactRef dataset_manifest_ref
        ResearchScopeRef scope_ref
        int scope_row_count
        ResearchTrigger trigger
        ResearchTaskMap tasks
        TypedRefList population_refs
        TypedRefList hypothesis_refs
        TypedRefList evidence_refs
        ParserVersionRefList candidate_refs
        ArtifactRef disposition_projection_ref
        FateCounts fate_counts
        Budget budget
        AttemptIndex attempts
        Progress progress
        string policy_version
    }
    RESEARCH_LEDGER_ENTRY {
        EventId event_id PK
        ResearchId research_id FK
        int seq
        datetime occurred_at
        int schema_version
        LedgerEventType event_type
        TypedRef subject_ref
        OperationId operation_id
        LedgerPayload payload
        DecisionOrigin decision_origin
    }
    PARSER_VERSION {
        ParserId parser_id PK
        int version PK
        ParserValidationStatus validation_status
    }
```

#### Dataset snapshot и ResearchScope

**Предложение v1.** Dataset snapshot описывается манифестом `{dataset_id, manifest_ref, dataset_row_count}`. Манифест фиксирует порядок и digest Parquet-файлов, RAW-колонку, тип и кодировку значения, порядок строк и общее число строк. Повторная регистрация того же снимка распознаётся по манифесту, а перезапись содержимого по прежнему URI обнаруживается по digest.

`ResearchScope = {scope_id, dataset_id, member_manifest_ref, scope_digest, scope_row_count}`. Workflow при запуске закрепляет весь snapshot либо уникальное подмножество Observation. `scope_digest` относится к каноническому списку членов. Внешний incident, затрагивающий несколько dataset snapshots, порождает отдельные scope и исследования для каждого снимка.

ResearchScope ограничивает **запись судеб**, но не область поиска отрицательных примеров: near-miss и dataset FP scan могут читать строки всего снимка, не расширяя ResearchScope.

#### Observation

- Неизменяемая запись `(dataset_id, row_index)`. Одинаковый текст в разных строках образует разные Observation.
- `raw_ref` указывает на исходную строку в неизменяемом Parquet-снимке; RAW не копируется в Population или LLM-контекст без необходимости.
- Для текстового входа v1 RAW — UTF-8 байты значения указанной колонки до преобразований. Пустая строка и `NULL` различаются. Некорректный снимок отклоняется до исследования либо получает явную причину по согласованной входной политике; единица отчёта до решения такой политики — строка Parquet, а не гарантированное исходное событие.

#### Population

- Хранит ссылки, а не копии строк. Пересечения разрешены.
- Агент предлагает цель и состав, код создаёт новую ревизию. Проверка ссылается на конкретную `PopulationRef`.
- Population является рабочей гипотезой группировки, а не Family и не долговременным знанием.

#### Hypothesis и Evidence

- Тезис и область проверки фиксируются при регистрации. Изменение тезиса создаёт новую Hypothesis с новым `claim_hash`.
- Код вычисляет `claim_hash`, регистрирует доказательства и меняет статус. Модельная confidence в схеме отсутствует.
- `Evidence` неизменяемо. Результат содержит версию метода проверки и точную область прогона внутри `checks_ref` и `result_ref`.
- `EvidenceSubjectRef` — полиморфная ссылка на `HypothesisRef | ParserVersionRef | IncidentRef | DispatchRef`. DispatchRef позволяет привязать overlap report и dispatch comparison к точной кандидатной ревизии без фиктивной гипотезы. Поэтому Evidence может существовать без связи с Hypothesis.

Варианты `Claim`:

| Вариант | Предмет утверждения |
|---|---|
| `family_membership` | Наблюдения или Population принадлежат конкретной структурной Family |
| `format` | Область проверки имеет указанный `FormatKey` |
| `source` | Область проверки связана с Source на основании содержимого и доказательств |
| `event_mapping` | Family и selector соответствуют указанному `EventTypeKey` |

`EvidenceKind`: `positive_match`, `exact_extraction`, `near_miss`, `dataset_fp_scan`, `golden`, `cross_field_invariant`, `downstream_check`, `dispatch_comparison`.

`EvidenceVerdict`: `supports | contradicts | inconclusive`.

Near-miss подбирает код из соседних Population. `dataset_fp_scan` выполняется кодом по всему датасету; позитивных примеров без отрицательных недостаточно для подтверждения структурной гипотезы.

Отчёт FP scan разделяет:

- известные положительные и известные отрицательные примеры;
- совпадения без метки за пределами исходной Population;
- пропущенные размеченные положительные примеры.

**Неразмеченное совпадение не равно ложному срабатыванию.** Оно получает `inconclusive` и отдельную задачу проверки: это может быть новый верный пример. FP и FP rate считаются только на достоверно отрицательном знаменателе; объём неразмеченной части показывается отдельно. Для оценки переноса предлагается holdout corpus, недоступный агенту при разработке кандидата. До проверки на новом снимке результат подписывается «проверено на данном снимке».

#### RAW-span, нормализация и семантическая роль

**Предложение v1.** Извлечение, преобразование и семантическая интерпретация являются тремя отдельными основаниями:

| Контракт | Несущие поля и проверка |
|---|---|
| `RawSpan` | `observation_ref`, `start_byte`, `end_byte` в согласованной кодировке. Валидатор проверяет границы `[start_byte, end_byte)` и точное равенство лексемы срезу RAW |
| `ExtractedValue` | Внутренний `field_key` и один или несколько `RawSpan`. Повторные лексемы различаются позициями |
| `NormalizedField` | Нормализованное `value`, ссылки на все входные spans и `transform_ref` с версией преобразования |
| `SemanticRoleMapping` | Отдельная `mapping_ref`, версия справочника и Evidence для роли вроде `destination.port` или типа события |

Нормализованное значение не обязано буквально совпадать с RAW: `port=00443` даёт точную лексему `00443` на интервале `[5,10)`, затем преобразование в целое даёт `443`. Это доказывает извлечение и типовое преобразование, но **не доказывает роль destination**. Производное значение с несколькими входами ссылается на каждый вход. Значение, подставленное по правилу или по умолчанию, маркируется явно и не увеличивает explained RAW.

Для пилота `explained_fraction` предлагается считать как длину объединения подтверждённых RAW-интервалов в байтах, делённую на длину RAW. Пересекающиеся интервалы учитываются один раз. Литералы грамматики включаются только как отдельно размеченные и проверенные spans. `residue` — дополнение объединения; произвольный захват всей строки без доказательства не засчитывается как объяснённый RAW. Пустая RAW имеет нулевой остаток и неопределённую долю.

#### RecordDisposition и coverage

- Одна текущая судьба на пару `(research_id, observation_id)`; уникальность обеспечивает код.
- История изменений находится в Ledger, текущая проекция — в Workspace и отражается ссылкой в ResearchState.
- `Fate`: `pending | covered | unknown | ambiguous | error | deferred | needs_human`.
- При открытии исследования каждая строка входного снимка получает судьбу. В итоговой проекции `pending` отсутствует.
- Для `covered` обязательны `parser_ref` и Evidence разбора строки. В исследовании это может быть validated candidate; в Production — опубликованная версия из активной dispatch revision.
- `unknown` объединяет отсутствие маршрута и невозможность получить проверенный результат. Причина обязательно уточняется через `reason_code`.
- `ambiguous` означает несколько неразрешённых маршрутов или конкурирующих структурных интерпретаций. Система не выбирает одну из них произвольно.
- `error` означает технический отказ инструмента, парсера или sandbox и не смешивается с исследовательской неопределённостью.
- `budget_exhausted` остаётся терминальным статусом ResearchTask, но для строки является `reason_code`, обычно при судьбе `unknown`.

Начальный каталог соответствий судеб и причин:

| Fate | Примеры `reason_code` | Смысл |
|---|---|---|
| `pending` | `not_started`, `in_progress` | Исследование строки ещё не завершено; недопустимо в final research projection |
| `covered` | `validated_parse` | Конкретная версия парсера успешно и проверяемо покрыла строку |
| `unknown` | `no_matching_route`, `insufficient_evidence`, `budget_exhausted`, `no_progress` | Покрытия нет; причина разделяет отсутствие маршрута, нехватку доказательств и остановку исследования |
| `ambiguous` | `unresolved_route_overlap`, `ambiguous_family` | Есть несколько равноправных маршрутов или структурных интерпретаций, детерминированный выбор запрещён |
| `error` | `parser_exception`, `parser_timeout`, `resource_limit`, `sandbox_failure`, `tool_error` | Технический сбой, требующий эксплуатационного сигнала или инцидента |
| `deferred` | `deferred_by_policy`, `low_priority`, `awaiting_new_evidence` | Строка сознательно отложена |
| `needs_human` | `structural_review_required` | Для судьбы синтаксического разбора нужен человеческий вход |

Каталог reason codes версионируется исследовательской политикой. Он не подменяет подробные результаты в Evidence и Ledger.

**Fate описывает синтаксический разбор, а не полноту семантического знания.** `missing_ground_truth` и `semantic_review_required` относятся к отдельной семантической задаче, `release_review_required` — к релизной. Если структура доказана, строка остаётся `covered`, даже когда EventMapping имеет `inconclusive` или требует человека. Семантический статус показывается рядом, а не скрывается внутри RecordDisposition.

При закрытии код проверяет равенство множеств «члены ResearchScope» и «строки с итоговой RecordDisposition», уникальность Observation, отсутствие `pending` и согласованность `fate_counts`. Неизменяемый итог исследования содержит `ScopeRef`, финальную проекцию, версии политики и валидатора, исходные ревизии судеб и закреплённые доказательства. Он сохраняется после очистки Workspace.

\[
\mathrm{research\ coverage} =
\frac{\#\{\text{Observation с текущей судьбой covered}\}}
{\#\{\text{уникальные Observation в ResearchScope}\}}
\]

Для пустого ResearchScope coverage не определён: выводятся «нет данных» и исходные счётчики, а не ноль процентов. Пересечения Population на расчёт не влияют. Research coverage и Production coverage подписываются отдельно.

#### DatasetDispositionProjection: сведение судеб между исследованиями

Per-research проекции не перезаписываются. Поверх них код строит отдельную dataset-scoped проекцию, которая сохраняется между исследованиями и не входит ни в эфемерный Workspace, ни в global Registry.

```mermaid
erDiagram
    RESEARCH_STATE ||--o{ RECORD_DISPOSITION : finalizes
    RECORD_DISPOSITION |o--o{ DATASET_DISPOSITION : source_disposition_ref
    DATASET_DISPOSITION_PROJECTION ||--o{ DATASET_DISPOSITION : entries
    OBSERVATION ||--o{ DATASET_DISPOSITION : projection_history
    PARSER_VERSION |o--o{ DATASET_DISPOSITION : parser_ref

    DATASET_DISPOSITION_PROJECTION {
        DatasetId dataset_id PK
        int projection_revision PK
        ArtifactRef dataset_manifest_ref
        int dataset_row_count
        ArtifactRef dispositions_ref
        FateCounts fate_counts
        ResearchRefList source_research_refs
        int last_close_seq
    }
    DATASET_DISPOSITION {
        DatasetId dataset_id PK
        int projection_revision PK
        ObservationId observation_id FK
        Fate fate
        ParserVersionRef parser_ref "nullable"
        string reason_code "nullable"
        ResearchRef source_research_ref "nullable"
        DispositionRef source_disposition_ref "nullable"
        int research_close_seq "nullable"
    }
    RECORD_DISPOSITION {
        DispositionId disposition_id PK
        ResearchId research_id FK
        ObservationId observation_id FK
        Fate fate
        int revision
    }
    OBSERVATION {
        ObservationId observation_id PK
        DatasetId dataset_id FK
        int row_index
    }
    RESEARCH_STATE {
        ResearchId research_id PK
        DatasetId dataset_id FK
        int revision
    }
    PARSER_VERSION {
        ParserId parser_id PK
        int version PK
    }
```

`DatasetDisposition` — значение внутри неизменяемой `DatasetDispositionProjection`, а не самостоятельное подтверждённое знание. Начальная проекция содержит каждую Observation входного dataset snapshot с судьбой `pending` и пустыми source-ссылками.

Детерминированное precedence-правило:

1. В сведение попадают только **закрытые** исследования с итоговой per-research проекцией без `pending`. Активное исследование текущую dataset projection не меняет.
2. Код сериализует закрытие исследований на уровне dataset и присваивает монотонный `research_close_seq`. Порядок определяется этой последовательностью решений кода, а не временем запуска исследования или настенными часами.
3. Более поздняя итоговая проекция заменяет судьбы только для Observation из **своего входного scope**. Судьбы остальных строк сохраняются.
4. Для затронутой строки выигрывает судьба с большим `research_close_seq`, включая переход от `covered` к `unknown`, `ambiguous` или `error`. Прежние per-research записи и ConfirmedKnowledge при этом не удаляются, Production не меняется без ReleaseDecision.
5. `covered` требует ссылки на parser version, validated на момент закрытия исследования. Принадлежность к активной Production dispatch revision не требуется: операционное покрытие считается отдельно.

**Предложение v1 для публикации закрытия.** Для `(dataset_id, research_id)` существует ровно одна квитанция с `research_close_seq` и новой `projection_revision`. Обновление выполняется условно по ожидаемому предшественнику; при конкурирующем закрытии сведение пересчитывается на актуальной основе. Повтор после потери ответа возвращает прежнюю квитанцию. Итог исследования, seq, проекция и счётчики публикуются как один согласованный пакет.

Таким образом, dataset projection отражает **последнюю завершённую оценку**, а не исторический максимум когда-либо достигнутого покрытия. Например, позднее исследование инцидента может закончиться `unknown + budget_exhausted`; это изменит dataset research fate, но не удалит уже проверенный парсер и не остановит Production.

\[
\mathrm{dataset\ research\ coverage} =
\frac{\#\{\text{DatasetDisposition с судьбой covered в последней projection revision}\}}
{\#\{\text{Observation во входном dataset snapshot}\}}
\]

Для пустого dataset snapshot coverage не определён. `pending` допустим в dataset projection для строк, которые ещё не вошли ни в одно завершённое исследование.

Production coverage — `успешные основные результаты / все уникальные терминальные основные исходы` закреплённого запуска или окна. Для незавершённого запуска отдельно видны назначенный объём, обработанный объём и остаток. Shadow, canary-контрольная когорта и ретроразбор имеют собственные подписанные срезы и не удваивают основной знаменатель. Транспортный повтор одного `execution_key` не создаёт второй исход.

**Пример знаменателей.** В снимке 1 000 строк первое исследование закрыло 800 как `covered` и 200 как `unknown`. Второе исследование имеет ResearchScope из трёх ранее покрытых строк: две сохранили `covered`, одна получила `unknown + budget_exhausted`. Research coverage второго исследования — **2/3**, новая dataset research coverage — **799/1 000**. В Production в этот момент могло не быть ни одного запуска.

### 3.3. Семейства, знания и релизные решения

```mermaid
erDiagram
    FAMILY ||--o{ PARSER_VERSION : versions
    FAMILY ||--o{ EVENT_MAPPING : mappings
    PARSER_VERSION o|--o{ PARSER_VERSION : based_on
    FAMILY |o--o{ CONFIRMED_KNOWLEDGE : subject
    SOURCE |o--o{ CONFIRMED_KNOWLEDGE : subject
    EVENT_MAPPING |o--o{ CONFIRMED_KNOWLEDGE : subject
    INCIDENT |o--o{ RELEASE_DECISION : incident_id
    DISPATCH_REVISION ||--o{ RELEASE_DECISION : previous_dispatch_ref
    DISPATCH_REVISION ||--o{ RELEASE_DECISION : target_dispatch_ref
    PARSER_VERSION }o--o{ RELEASE_DECISION : parser_refs
    RELEASE_DECISION ||--o{ DISPATCH_ASSIGNMENT : decision_ref

    FAMILY {
        FamilyId family_id PK
        int revision PK
        FormatKey format_key
        ArtifactRef skeleton_ref
    }
    PARSER_VERSION {
        ParserId parser_id PK
        int version PK
        FamilyRef family_ref FK
        ArtifactRef artifact_ref
        ArtifactRef schema_ref
        ArtifactRef matcher_ref
        ArtifactRef regression_corpus_ref
        ArtifactRef runtime_ref
        ParserVersionRef based_on "nullable"
        ParserValidationStatus validation_status
    }
    SOURCE {
        SourceId source_id PK
        int revision PK
        string identity
    }
    EVENT_MAPPING {
        EventMappingId mapping_id PK
        int revision PK
        FamilyRef family_ref FK
        ArtifactRef selector_ref
        EventTypeKey event_type
    }
    CONFIRMED_KNOWLEDGE {
        KnowledgeId knowledge_id PK
        int revision PK
        ClaimRef claim_ref
        KnowledgeSubjectRef subject
        ArtifactRef scope_ref
        DurableEvidenceRefList evidence_refs
        string confirmation_policy_version
        KnowledgeRef supersedes "nullable"
    }
    RELEASE_DECISION {
        ReleaseDecisionId decision_id PK
        OperationId operation_id
        IncidentId incident_id FK "nullable"
        ReleaseAction action
        DispatchRef previous_dispatch_ref FK
        DispatchRef target_dispatch_ref FK
        ParserVersionRefList parser_refs
        EvidenceRefList evidence_refs
        ArtifactRef assignment_policy_ref
        DecisionOrigin decision_origin
    }
    DISPATCH_ASSIGNMENT {
        AssignmentId assignment_id PK
        RouteScope scope
        int generation PK
        ReleaseDecisionRef decision_ref FK
        DispatchRef primary_dispatch_ref FK
        DispatchRef candidate_dispatch_ref "nullable"
        ReleaseMode mode
        ArtifactRef cohort_policy_ref "nullable"
    }
    DISPATCH_REVISION {
        DispatchId dispatch_id PK
        int revision PK
        DispatchRouteList routes
        string routing_policy_version
        ArtifactRef overlap_report_ref
        int schema_version
    }
    INCIDENT {
        IncidentId incident_id PK
        int revision
        IncidentStatus status
    }
```

#### Family, Source и EventMapping

- `Family = FormatKey + structural skeleton`. Код публикует её после подтверждения синтаксической гипотезы.
- Source не является обязательным атрибутом Family и остаётся независимой осью. Совпадение скелета не доказывает производителя.
- **Рабочее правило идентичности Family для пилота:** дополнительное необязательное поле допускает новую ревизию той же Family, если один парсер корректно разбирает оба варианта, прежние обязательные поля сохраняют смысл, а negative checks подтверждают границы с соседними Family. Если варианты требуют самостоятельных структурных селекторов и разных парсеров, код предлагает `split` и связывает исходную и новые FamilyRef. Изменение только EventMapping при неизменном синтаксисе меняет отображение, а не Family.
- EventMapping связывает Family и selector с типом события. Одна Family может отображаться в разные Event, один Event встречается в разных Family.
- `KnowledgeSubjectRef` — `FamilyRef | FormatKey | SourceRef | EventMappingRef`. Полиморфный subject не означает, что один объект знания одновременно подтверждает все оси.

#### ParserVersion

- Содержимое версии неизменяемо: artifact, schema, matcher, regression corpus, `runtime_ref`, family и based_on фиксируются при регистрации. `runtime_ref` закрепляет среду исполнения и значимые зависимости; релизные стадии проходит тот же digest без пересборки.
- `ParserValidationStatus` содержит только `candidate | validated | rejected` и описывает оценку точной сборки.
- `shadow | canary | published | rolled_back | deprecated` — исторические релизные стадии в конкретной области, а не единый текущий статус артефакта.
- Фактическое использование возвращается по DispatchAssignment и DispatchRoute: одна версия может быть снята с одного маршрута и продолжать обслуживать другой. Несколько версий могут сосуществовать в разных маршрутах.
- `update` заменяет версию для прежней области, `split` разводит структуры по семействам, `additive` сохраняет старый и новый форматы одновременно.

#### ConfirmedKnowledge

- Global, cross-dataset, immutable по ревизии.
- Публикатор записывает факт, область доказанности, версию confirmation policy и долговечные доказательства. `claim_ref` сохраняет типизированное утверждение и аргументы после очистки Workspace.
- `supersedes` связывает новую ревизию знания с прежней; старая ревизия не переписывается задним числом.
- **Предложение v1:** для поиска используются состояния `active`, `scope_limited`, `revoked`. Контрпример связывает противоречащее Evidence с прежним знанием; отзыв содержит основание и прежнюю ревизию даже без замещающего факта. Затронутые маршруты передаются в релизный контур, а уже выданные события сохраняют прежнюю объяснимость.

#### ReleaseDecision и DispatchRevision

- ReleaseDecision неизменяемо и содержит обе ревизии маршрутизации: предыдущую и целевую.
- `ReleaseAction`: `shadow | canary | publish | rollback`.
- Rollback создаёт новое решение и новую целевую ревизию, а не удаляет историю публикации.

`DispatchRef = (dispatch_id, revision)`. Сама DispatchRevision неизменяема; её создаёт код релизного контура. Допуск ревизии в Production выражается через ReleaseDecision и активный DispatchRef, а не через перезапись содержимого ревизии.

`DispatchRoute` — вложенная типизированная запись, а не самостоятельная Registry-сущность:

| Поле | Тип | Назначение |
|---|---|---|
| `route_key` | `str` | Стабильный ключ маршрута внутри ревизии |
| `position` | `int` | Позиция канонической сериализации; не является неявным приоритетом |
| `scope` | `RouteScope` | Область применимости маршрута; без lineage нельзя использовать host/device как обязательный контекст |
| `matcher_ref` | `ArtifactRef` | Неизменяемый matcher, определяющий применимость к RAW |
| `parser_ref` | `ParserVersionRef` | Точная версия исполняемого парсера |
| `family_ref` | `FamilyRef` | Ожидаемое семейство; код проверяет согласованность с `parser_ref.family_ref` |
| `priority` | `int` | Явный приоритет; меньшее значение wins среди подошедших маршрутов |

Перед `publish` код выполняет **dispatch publish-gate**:

1. Проверяет ссылки, digest артефактов, согласованность `matcher_ref → parser_ref → family_ref` и уникальность `route_key` и `position`.
2. Вычисляет пересечения matcher'ов в пересекающихся scope и сохраняет неизменяемый `overlap_report_ref`.
3. Отклоняет публикацию, если обнаруженное пересечение не разрешено разными явными приоритетами. Одного порядка `routes` недостаточно.
4. Проверка и её результат становятся частью доказательной опоры ReleaseDecision.

В Production сначала отбираются маршруты по scope и matcher, затем выбирается минимальный `priority`:

- нет подходящих маршрутов — `unknown`;
- один маршрут с минимальным приоритетом — запуск соответствующего парсера;
- несколько маршрутов с одинаковым минимальным приоритетом — `ambiguous`, парсер не выбирается произвольно;
- отказ выбранного парсера или sandbox — `error`.

Публикация блокируется для **обнаруженного** неразрешённого пересечения. Если статический анализ не может доказать отсутствие пересечения, а неоднозначность проявилась только на конкретной RAW-строке, Production фиксирует `ambiguous` и создаёт сигнал для Quality Feedback. Система не угадывает маршрут по позиции в списке.

Разные приоритеты делают выбор технически определённым, но не доказывают его смысловую правильность. **Предложение v1 — `dispatch_comparison`:** предыдущая и целевая DispatchRevision сравниваются на одних и тех же строках. Отчёт отдельно показывает смену победителя, ранее успешные строки, которые выпали, изменения схемы и значений и новые совпадения без метки. Ошибка на обязательном golden-примере блокирует допуск; неразмеченное изменение требует проверки или эскалации, а не автоматически считается регрессией.

| ReleaseAction | Фактическое поведение |
|---|---|
| `shadow` | Primary dispatch даёт единственный основной результат. Кандидат получает те же выбранные входы в отдельном lane и пишет сравнение; его результат не уходит потребителю и не запускает обычную unknown-цепочку |
| `canary` | Версионированная cohort policy по стабильному ключу Observation и salt назначает ровно одну обслуживающую ревизию на строку. Когорта воспроизводится при повторе |
| `publish` | Целевая ревизия обслуживает объявленную область. Уже закреплённый вход завершается с прежним DispatchRef |
| `rollback` | Создаются новое решение и новая целевая ревизия с восстановленными маршрутами. Исправление уже выданных событий выполняется отдельно |

**Точка активации — условная публикация одного DispatchAssignment.** Сначала код закрепляет артефакты, корпус, ревизии и Evidence. Затем обновляет `{scope, generation, decision_ref, primary_dispatch_ref, candidate_dispatch_ref?, mode, cohort_policy_ref?}` по ожидаемой `generation`. Незавершённая подготовка невидима Production. Повтор по `operation_id` после потери ответа находит прежнее решение; устаревшая исходная generation требует нового сравнения и допуска. Первый релиз ссылается на явно зарегистрированную пустую DispatchRevision. Для Evidence используется стабильный DispatchRef и digest канонического списка маршрутов, чтобы ссылка на отчёт не создавала цикл хэширования.

### 3.4. Качество и инциденты

```mermaid
erDiagram
    PARSER_VERSION |o--o{ QUALITY_SIGNAL : parser_scope
    INCIDENT }o--o{ QUALITY_SIGNAL : signal_refs
    INCIDENT |o--o{ EVIDENCE : subject_ref
    INCIDENT }o--o{ RESEARCH_STATE : research_links

    QUALITY_SIGNAL {
        SignalId signal_id PK
        SignalKind kind
        QualityScope scope
        WindowRef window_ref
        WindowRef baseline_ref "nullable"
        QualityMeasurement measurement
        string policy_version
        EvidenceRefList evidence_refs
    }
    INCIDENT {
        IncidentId incident_id PK
        Digest dedup_key
        int revision
        IncidentStatus status
        QualityScope scope
        SignalRefList signal_refs
        EvidenceRefList evidence_refs
        ResearchLinkList research_links
        ChangeKind change_kind "nullable"
        ReleaseDecisionRefList release_decision_refs
        EvidenceRef resolution_evidence_ref "nullable"
    }
    EVIDENCE {
        EvidenceId evidence_id PK
        EvidenceSubjectRef subject_ref
        EvidenceKind kind
        EvidenceVerdict verdict
        ArtifactRef result_ref
    }
    PARSER_VERSION {
        ParserId parser_id PK
        int version PK
    }
    RESEARCH_STATE {
        ResearchId research_id PK
        int revision
        ResearchTrigger trigger
    }
```

- `WindowRef` — неизменяемый манифест набора запусков и строк: правило включения, временная или порядковая ось, размер и версия выборки. Без надёжного времени события используются именованные партии или порядок обработки с явной подписью.
- `QualityScope` — `RawSlice | ParserVersionSlice`. RawSlice позволяет наблюдать сырые структурные отпечатки независимо от выбранного парсера и результата разбора. Ключ среза не утверждает достоверный Source.
- `QualityMeasurement` — `CountRatio | ProfileRef`. CountRatio хранит числитель и знаменатель, ProfileRef — профиль и размер выборки.
- QualitySignal неизменяем и относится к конкретному окну; окно может объединять несколько пакетов.
- Incident глобален относительно датасета и обновляется ревизиями. Агент предлагает триаж и объяснение, код проверяет основания и записывает итог.
- Один Incident допускает несколько окон, `research_links` и `release_decision_refs`: повторное расследование не стирает первую попытку. `resolved` ссылается на фактическую контрольную проверку после активации; при отсутствии нового окна инцидент ожидает её. Для `closed_no_change` сохраняются причина и основания.
- Дедупликация доставки по `signal_id` и объединение проявлений по `dedup_key` — разные операции. Новое окно добавляет Evidence к открытому инциденту; новый эпизод после закрытия связывается с предыдущим. При несовместимой методике или недостатке наблюдений результат — `incomparable` или `insufficient_data`, а не доказанная деградация.
- `ChangeKind`: `update | split | additive`. Решение фиксируется только после проверенного разбора; `rollback` является ReleaseAction, а не ChangeKind.
- Health digest является компактным DTO над сигналами и доказательствами, а не отдельным потоком RAW-событий.

### 3.5. Нормализованное событие

Для любого терминального исхода Production, включая `unknown`, `ambiguous` и `error`, предлагается immutable `ExecutionRecord`:

| Поле | Тип и назначение |
|---|---|
| `execution_key` | `(run_id, observation_ref, lane)`. `lane = primary / shadow / retro`; транспортный повтор не создаёт новый факт |
| `assignment_ref`, `decision_ref` | Назначение и решение, на основании которых начат запуск |
| `dispatch_ref`, `mode`, `cohort` | Фактическая ревизия, режим и когорта |
| `route_key?`, `candidate_route_keys` | Выбранный маршрут либо конкуренты при ambiguous |
| `parser_ref?` | Точная версия, если она была выбрана |
| `outcome`, `reason_code`, `stage` | Исход, причина и стадия отказа |

Если matcher завершился технической ошибкой и возможный победитель неизвестен, выдача результата останавливается с `error`. Исполнитель не перебирает маршруты скрытно после ошибки победителя.

Нормализованное событие — успешный выходной DTO Production, а не Registry-сущность. Минимальный конверт:

| Поле | Тип | Назначение |
|---|---|---|
| `result_id` | `ResultId` | Идентичность выданного результата и связь с ExecutionRecord |
| `observation_ref` | `ObservationRef` | Однозначная связь с RAW |
| `parser_id` | `ParserId` | Идентификатор применённого парсера |
| `version` | `int` | Точная версия парсера |
| `family_id`, `family_ref` | `FamilyId`, `FamilyRef` | Семейство и его точная ревизия |
| `dispatch_ref`, `route_key` | `DispatchRef`, `str` | Фактически выбранные ревизия и маршрут |
| `schema_ref` | `ArtifactRef` | Схема нормализованного payload |
| `field_origins_ref` | `ArtifactRef` | RAW-spans, transforms и происхождение каждого поля |
| `mapping_refs` | `MappingRefList` | Применённые семантические отображения и версии справочников |
| `payload` | `NormalizedPayload` | Извлечённые и нормализованные значения |

По `(parser_id, version)` система находит затронутые результаты, а по RAW-ссылке выполняет ретро-перепарсинг после подтверждённой ошибки.

**Исправление уже выданного результата** выполняется новым `run_id` со ссылкой на исходный запуск и причину. Коррекция связывает прежний `result_id` с новым результатом либо с явным отзывом, если строка теперь не разобрана. Старый результат не переписывается; потребитель выбирает актуальную ревизию по версионированному контракту коррекций. Rollback маршрутов сам по себе не исправляет уже выданные события.

### 3.6. ResearchState

ResearchState — текущая проекция одного исследования одного неизменяемого входного снимка. Единственный писатель — детерминированный workflow.

В состояние входят:

- идентичность, ревизия, `dataset_manifest_ref`, `scope_ref`, `scope_row_count` и согласованные с ними счётчики;
- `trigger`: `dataset | unknown_batch | incident` с типизированной ссылкой на вход;
- текущие ResearchTask и ссылки на Population, Hypothesis, Evidence и ParserVersion candidates;
- ссылка на disposition projection и согласованные с той же ревизией `fate_counts`;
- лимиты и расход Budget, AttemptIndex по `(claim_hash, scope)` и Progress для оценки marginal utility;
- `policy_version`.

Для v1 единица лимита Budget — **логический вызов, не токен**. Код ведёт отдельные лимиты и счётчики LLM-вызовов и tool-вызовов на ResearchTask, а также суммарные лимиты и счётчики тех же типов на всё исследование. Агент видит доступный остаток, но не меняет лимиты.

Число вызовов не отражает стоимость полного скана, поэтому отдельно измеряются обработанные строки, время, фактические сетевые попытки и ручной труд. **Предложение v1:** логический вызов резервируется до отправки и учитывается однократно по `operation_id`; физические повторы имеют отдельный лимит. Если внешний эффект произошёл, но подтверждение потеряно, система сохраняет неопределённый исход и применяет политику повтора, а не утверждает, что вызова не было. Числовые значения и stop-guards относятся к шагу контракта исследования.

Ключ AttemptIndex учитывает `claim_hash`, область, вид действия, версии входов и проверки. Новые доказательства или новая версия метода допускают повторную проверку прежнего тезиса, а не считаются бесполезным дубликатом.

В ResearchState **не входят** RAW, полные выборки, подробные результаты прогонов, содержимое Registry, история операций и бесконечная история диалога. Они находятся в артефактах, Registry или Ledger. Техническая история Temporal не заменяет предметный ResearchLedger.

### 3.7. ResearchLedger

Ledger append-only. Повтор логической операции использует тот же `event_id`; `(research_id, seq)` задаёт порядок внутри исследования. `operation_id` связывает предложение, проверку и решение. `decision_origin` принимает `code | agent_proposal | human_input`, но писателем записи всегда остаётся код.

**Предлагаемый контракт сбоя.** Разные события одной операции имеют детерминированные `event_id` по типу и порядку внутри `operation_id`. Внешний результат сначала закрепляется по ключу операции; workflow применяет квитанцию с результатом и digest один раз и доводит Ledger до подтверждения. Пока обязательные записи не подтверждены, зависимое решение не считается завершённым. Сверка после сбоя дописывает отсутствующую часть без требования общей транзакции между Temporal, Ledger и artifact storage. Повтор с другими данными под уже использованным ключом является конфликтом, а не новой операцией.

| Тип события | Что фиксируется |
|---|---|
| `research_opened`, `research_closed` | Входной снимок, итог и итоговая проекция судеб |
| `task_state_changed` | Статус задачи и reason code |
| `proposal_received`, `proposal_decided` | Предложение, решение кода и причина; различие propose и commit |
| `population_revised` | Принятая ревизия группы |
| `hypothesis_registered`, `hypothesis_state_changed` | Claim hash, тезис по ссылке и результат проверки |
| `check_completed` | Evidence и версия проверки |
| `budget_charged`, `stop_recorded` | Расход и основание остановки |
| `dispositions_committed` | Ревизия проекции и пакет изменений судеб |
| `candidate_registered`, `knowledge_committed` | Зарегистрированный кандидат или подтверждённое знание |
| `incident_linked`, `release_decision_observed`, `human_input_recorded` | Внешние решения и человеческий вход по ссылкам |

### 3.8. Сводка владения и версионирования

| Сущность | Scope | Изменяемость | Писатель | Версионирование |
|---|---|---|---|---|
| Dataset snapshot | Dataset | Immutable manifest | Код входа | `manifest_ref`, file digests, `dataset_row_count` |
| Observation | Dataset | Immutable | Код входа | Неизменяемый dataset snapshot и row_index |
| ResearchScope | Research / Dataset | Immutable | Код workflow | `scope_digest`, `member_manifest_ref`, `scope_row_count` |
| Population | Dataset | Новые ревизии | Агент предлагает, код записывает | `revision`; проверки используют PopulationRef |
| Hypothesis | Research / Dataset | Claim immutable, статус и Evidence ревизируются | Агент предлагает Claim, код владеет записью | `revision`, новый Claim = новая Hypothesis |
| Evidence | Dataset или durable | Immutable | Код проверки | Версия метода в checks/result artifacts |
| RecordDisposition | Research | Текущая ревизия | Код workflow | `revision`; история в Ledger |
| DatasetDispositionProjection | Dataset | Immutable по ревизии | Код сведения закрытых исследований | `(dataset_id, projection_revision)`, `research_close_seq` |
| DatasetDisposition | Dataset projection | Immutable внутри projection | Код сведения; агент не пишет | `(dataset_id, projection_revision, observation_id)` |
| ResearchTask | Research | Mutable status | Код workflow; человек даёт вход при эскалации | Через ResearchState revision и Ledger |
| ResearchState | Research | Mutable projection | Только код workflow | `revision` |
| ResearchLedgerEntry | Research | Immutable, append-only | Только код activity | `schema_version`, `seq` |
| Family | Global | Immutable по ревизии | Код публикатора | `revision` |
| ParserVersion | Global | Содержимое immutable, validation status ревизируется отдельно | Код регистрации и валидатор; релизные стадии пишет код релиза | `(parser_id, version)`, `runtime_ref` |
| DispatchAssignment | Route scope | Условно обновляемый манифест назначения, история immutable через решения | Только код релизного контура | `(assignment_id, generation)`, точные decision и DispatchRefs |
| Source | Global | Immutable по ревизии | Код публикатора | `revision` |
| EventMapping | Global | Immutable по ревизии | Код публикатора | `revision` |
| ConfirmedKnowledge | Global | Immutable по ревизии | Код публикатора | `revision`, `supersedes` |
| QualitySignal | Window / Raw или Parser scope | Immutable | Код монитора | `policy_version`, WindowRef |
| Incident | Global относительно датасета | Mutable через ревизии | Код Quality Feedback | `revision` |
| ReleaseDecision | Global | Immutable | Код релизного контура | Точные previous/target DispatchRef, `operation_id` |
| ExecutionRecord | Production run | Immutable | Код Production | `(run_id, observation_ref, lane)` |
| DispatchRevision | Global | Immutable | Код релизного контура | `(dispatch_id, revision)`, `schema_version`, immutable overlap report |

### 3.9. Каталоги состояний без правил переходов

| Объект | Состояния | Владелец результирующего решения |
|---|---|---|
| ResearchTask | `queued`, `running` | Код workflow |
| ResearchTask, терминальные | `validated`, `unresolved`, `needs_human`, `deferred`, `budget_exhausted` | Код workflow; при `needs_human` содержательный ответ принадлежит человеку |
| Hypothesis | `proposed`, `checking`, `confirmed`, `rejected`, `inconclusive` | Агент владеет предложением, код — всеми статусами |
| ParserVersion, validation | `candidate`, `validated`, `rejected` | Код валидатора |
| ParserReleaseStage, история по области | `shadow`, `canary`, `published`, `rolled_back`, `deprecated` | Код релизного контура; человек даёт вход по эскалации |
| DispatchAssignment | `primary`, `candidate`; режим `shadow / canary / single`. Фактическая роль читается из манифеста, а не из ParserVersion | Код релизного контура |
| Incident | `open`, `triaging`, `investigating`, `release_pending`, `deferred`, `needs_human`, `resolved`, `closed_no_change` | Код Quality Feedback; агент предлагает триаж, человек отвечает на эскалацию |

Терминальность относится к конкретной ResearchTask. Возврат к отложенному случаю представляется новой задачей со ссылкой на прежнюю. Этот раздел не задаёт разрешённые переходы и guards.

### 3.10. Показатели пилота

| Метрика | Как считать и читать |
|---|---|
| Бухгалтерия входа | В завершённом Production run `success + unknown + ambiguous + error` равно числу назначенных уникальных Observation. Для незавершённого отдельно виден остаток |
| Три покрытия | Research, dataset research и Production coverage показываются как дроби с числителем, знаменателем, scope и точной ревизией |
| Полнота извлечения | Для суммарной доли байтов — сумма объяснённых байтов / сумма RAW-байтов. Распределение построчных долей считается отдельно. Пустая RAW имеет неопределённую долю |
| Точность на эталоне | Для matcher — TP, FP, FN только на размеченной части. Для полей отдельно проверяются лексема, нормализованное значение и семантическая роль. Объём и происхождение разметки видны обязательно |
| Редкие структуры | Метрики показываются не только по всему входу, но и по Family и структурным срезам, чтобы частый простой шаблон не скрывал редкие ошибки |
| Дрейф и стабильность | RAW-отпечатки, доли unmatched/ambiguous/error, профили полей, инварианты и downstream-сигналы сравниваются по согласованным окнам и когортам. Смена состава входа сама по себе не доказывает деградацию парсера |
| Польза Discovery | Новые доказанно покрытые строки, принятые Family, стоимость и время до первого validated candidate, обработанные строки и ручной труд. Повторное использование Registry показывается отдельно |
| Семантическая уверенность | Доля результатов с подтверждёнными Source/EventMapping и размер неопределённой части. Не смешивается с синтаксическим coverage |

Высокие coverage и explained_fraction совместимы с неверной ролью поля. Для каждого сигнала пилот должен показать конкретную обнаруживаемую ошибку и класс ошибок, который остаётся слепой зоной.

## 4. Глоссарий

| Термин | Определение |
|---|---|
| **Activity** | Temporal-операция для недетерминированной работы: вызова LLM, инструмента, проверки или записи. Должна быть идемпотентной на уровне логического результата |
| **Additive** | Исход инцидента, при котором новая структура добавляется без удаления прежней: версии форматов сосуществуют |
| **Ambiguous** | Судьба строки с несколькими равноправными маршрутами или интерпретациями, для которых нет явного детерминированного разрешения |
| **Agent / Research Agent** | LLM-компонент, который исследует состояние через инструменты и предлагает действия. Не публикует знания и не меняет production-парсеры |
| **ArtifactRef** | Ссылка на неизменяемый артефакт с идентификатором, расположением и digest. Долговечный манифест дополнительно связывает класс доступа, владельца, retention и зависимости |
| **Attempt / AttemptIndex** | Учёт уже выполненных действий по хэшу гипотезы и области проверки; предотвращает повторение одинаковых попыток |
| **Baseline** | Базовое окно или профиль, с которым монитор сравнивает текущие измерения |
| **Budget** | Кодово контролируемые лимиты и расход исследования. Агент не может самостоятельно увеличить лимит |
| **Canary** | Релизное состояние, в котором версия обслуживает ограниченную долю реального маршрута |
| **Claim** | Типизированное утверждение Hypothesis о Family, Format, Source или EventMapping |
| **Claim hash** | Digest канонического Claim и его области, используемый для дедупликации исследований |
| **ConfirmedKnowledge** | Долговременная запись подтверждённого факта с областью применимости, политикой подтверждения и доказательствами |
| **Coverage** | Доля записей с судьбой `covered`. Research coverage считается по входу исследования, dataset research coverage — по последней сведённой dataset projection, Production coverage — по активной dispatch revision |
| **Dataset snapshot** | Неизменяемый Parquet-вход с манифестом файлов, RAW-колонки, порядка и числа строк, обеспечивающий стабильную адресацию Observation |
| **DatasetDispositionProjection** | Неизменяемая ревизия сведённых судеб всех строк dataset snapshot, построенная кодом из закрытых исследований по `research_close_seq` |
| **DatasetDisposition** | Значение судьбы одной Observation внутри конкретной DatasetDispositionProjection со ссылкой на исходную RecordDisposition |
| **Decision origin** | Происхождение решения: код, предложение агента или человеческий вход. Не меняет единственного кодового писателя Ledger |
| **Dedup key** | Канонический ключ, по которому обработчик объединяет повторные проявления одного инцидента |
| **DispatchRevision** | Неизменяемая ревизия production-маршрутов с явными scope и priority, ссылками `matcher_ref → parser_ref → family_ref` и отчётом проверки пересечений |
| **DispatchRoute** | Вложенная запись DispatchRevision: scope, matcher, точная parser version, family и явный priority. Позиция в списке не разрешает неоднозначность |
| **DispatchAssignment** | Согласованный манифест фактического назначения primary/candidate dispatch для scope с generation, режимом и cohort policy. Его условная публикация является точкой активации |
| **Dispatch comparison** | Evidence, сравнивающее предыдущую и целевую DispatchRevision на одних строках: победители, выпавшие успехи, значения, схемы и неразмеченные изменения |
| **Discovery** | Контур исследования неизвестных данных, проверки гипотез и создания кандидатов |
| **Downstream check** | Проверка результата потребителем или последующим инвариантом; может обнаружить ошибку, невидимую техническому валидатору |
| **DurableEvidenceRef** | Ссылка на доказательство, сохраняемое после закрытия Workspace в разрешённой маскированной форме |
| **Event / EventTypeKey** | Семантический тип произошедшего события, независимый от синтаксиса и источника |
| **EventMapping** | Подтверждённое отображение Family и selector в EventTypeKey |
| **ExecutionRecord** | Неизменяемый факт любого Production-исхода с `execution_key`, фактическим dispatch, маршрутом или конкурентами, parser_ref, outcome, reason и stage |
| **Evidence** | Неизменяемый результат проверки с вердиктом, входами, методом и областью прогона |
| **Error** | Судьба строки при техническом отказе парсера, sandbox или инструмента; не означает исследовательскую неопределённость |
| **Explained fraction** | Доля исходной записи, объяснённая результатом разбора; точная единица измерения задаётся контрактом мониторинга |
| **Family** | Повторяемая синтаксическая структура `FormatKey + skeleton`, обслуживаемая одним валидируемым парсером |
| **Fate** | Судьба Observation в Research или Dataset projection: `pending`, `covered`, `unknown`, `ambiguous`, `error`, `deferred` или `needs_human`; причина хранится отдельно |
| **Feature Set** | Вычисленные кодом признаки Observation: синтаксические, лексические и статистические |
| **Format / FormatKey** | Технический синтаксис записи, например CEF, JSON или syslog-like. Не доказывает Source или Event |
| **Golden corpus** | Проверенный эталонный корпус входов и ожидаемых результатов |
| **Health digest** | Компактная сводка качества для агента: инцидент, область, сигналы, окна и ссылки на доказательства |
| **Holdout corpus** | Отложенный корпус, недоступный агенту при разработке кандидата и используемый для более честной оценки переноса |
| **Hypothesis** | Неподтверждённое типизированное утверждение с фиксированной областью проверки |
| **Incident** | Ревизируемая запись подозрения или подтверждённой проблемы качества со сигналами, доказательствами и итогом разбора |
| **Knowledge Registry / Registry** | Долговременное cross-dataset хранилище подтверждённых знаний и допущенных релизных артефактов |
| **Ledger / ResearchLedger** | Append-only предметная история исследования, которую пишет только код |
| **Marginal utility** | Полезный прирост результата от следующего действия; критерий остановки применяет код |
| **Masked sample** | Структурно-сохраняющая token-level репрезентация RAW для LLM и durable evidence; сохраняет скелет, spans, классы и длины токенов |
| **Near-miss** | Отрицательный пример, почти соответствующий гипотезе, но нарушающий проверяемую структуру |
| **Normalized event** | Структурированный результат Production с RAW-ссылкой и parser lineage |
| **Observation** | Неизменяемая исходная строка, идентифицируемая dataset snapshot и row_index |
| **Parser candidate** | Зарегистрированная ParserVersion, ещё не допущенная в Production |
| **Parser lineage** | `parser_id + version + family_id`, сохраняемые в каждом нормализованном событии |
| **ParserVersion** | Неизменяемый набор parser artifact, schema, matcher, regression corpus и runtime. Validation, релизная история и фактическая роль в DispatchAssignment хранятся отдельно |
| **Population** | Временная dataset-scoped группа ссылок на Observation с исследовательской целью; пересечения разрешены |
| **Production** | Контур детерминированной маршрутизации и исполнения опубликованных парсеров без LLM |
| **Progress** | Накопленные показатели продвижения исследования, используемые для stop-критериев |
| **Propose / Commit** | Разделение предложения агента и кодового решения о применении или публикации |
| **Publish gate** | Кодовая проверка перед публикацией. Для DispatchRevision включает детекцию пересечений matcher'ов и запрет неразрешённых приоритетами пересечений |
| **Quality Feedback** | Контур сигналов, инцидентов и релизного управления, возвращающий проблемы в Discovery |
| **QualitySignal** | Неизменяемое измерение качества в конкретном окне и области |
| **RAW** | Исходная неизменяемая строка лога; единственный источник истины о её содержимом |
| **RawSlice** | Область мониторинга сырых строк, не зависящая от parser version и исхода разбора |
| **RawSpan** | Байтовый интервал `[start_byte, end_byte)` на Observation, доказывающий точную извлечённую лексему до нормализации |
| **Raw expired** | Признак правомерно истёкшего RAW: прежний вердикт доступен, но новый прогон ограничен и требует допустимого корпуса |
| **RecordDisposition** | Единственная текущая судьба записи в рамках исследования |
| **Reason code** | Типизированная причина судьбы строки: например, `budget_exhausted`, `unresolved_route_overlap` или `parser_timeout`; не смешивается с самой Fate |
| **ReleaseDecision** | Неизменяемое решение shadow, canary, publish или rollback с точными dispatch revisions, assignment policy и operation_id; активация происходит через DispatchAssignment |
| **ResearchState** | Текущая модель мира исследования, необходимая workflow для следующего решения |
| **Research close seq** | Монотонная последовательность закрытия исследований на dataset, по которой код сводит судьбы без зависимости от настенных часов |
| **ResearchScope** | Закреплённое множество уникальных Observation одного dataset snapshot с manifest, digest и числом строк; знаменатель Research coverage и граница записи судеб |
| **ResearchTask** | Единица исследования со своим scope, статусом и результатом |
| **Residue** | Необъяснённая часть исходной записи после разбора; единица измерения фиксируется отдельно |
| **Rollback** | Новое релизное решение, восстанавливающее прежнюю маршрутизацию без удаления истории |
| **Sandbox** | Изолированная среда исполнения parser artifact с лимитами ресурсов и без сети/ФС |
| **Shadow** | Параллельное исполнение кандидата без замены основного production-результата |
| **Source** | Независимая ось знаний о предполагаемом производителе или продукте; подтверждается собственными доказательствами |
| **SemanticRoleMapping** | Отдельное отображение извлечённого значения в семантическую роль с MappingRef, версией справочника и собственными доказательствами |
| **Split** | Исход инцидента, разводящий ранее объединённые структуры по разным Family и маршрутам |
| **Temporal** | Оркестратор жизненного цикла, ожиданий, восстановления и повторов; не владелец исследовательских решений |
| **TransformRef** | Ссылка на версионированное преобразование RAW-лексемы в нормализованное значение; не заменяет доказательство семантической роли |
| **Unknown** | Непокрытый исход без неоднозначности или технической ошибки. В Production передаётся в Discovery со ссылками на RAW и dispatch revision; причина уточняется через `reason_code` |
| **Update** | Исход инцидента, заменяющий версию для прежней области применимости |
| **Validated** | Код подтвердил заявленный результат. Не означает опубликовано |
| **Published** | Релизный контур допустил конкретную версию в Production через dispatch revision |
| **Window / WindowRef** | Конкретное окно измерения качества, потенциально охватывающее несколько пакетов |
| **Workflow исследования** | Детерминированный Temporal workflow, владеющий ResearchState и применяющий результаты activities |
| **Workspace** | Эфемерное dataset-scoped пространство рабочих групп, гипотез, выборок и результатов проверок |

## 5. Открытые вопросы следующих шагов

1. Что потребителю нужно первым — структурированный текст, Source или Event? Какие поля обязательны и какое поведение допустимо при неизвестном значении?
2. Какие эталоны доступны для Source и EventMapping, кто разбирает разногласия и что отправляется человеку при отсутствии эталона?
3. Какие справочники задают FormatKey и EventTypeKey, кто владеет их версиями и как обозначаются вложенные форматы?
4. Насколько рабочее правило идентичности Family из §3.3 согласуется с размеченными пограничными парами? Валидатор и эксперт должны документировать разногласия и выпустить версию правила `family_split`.
5. Какой RAW получает v1, встречаются ли NULL, двоичные, склеенные или разорванные события? До решения отчёты подписываются в строках Parquet.
6. Как формируются сопоставимые окна и RawSlice без lineage, какие spans входят в explained_fraction и каковы baseline, минимальный объём и пороги?
7. Каковы сроки хранения и классы доступа для RAW, доказательств, регрессионных корпусов и исправленных результатов?
8. В каких случаях релиз, закрытие инцидента или коррекция уже выданного события требует человека?
9. Какие численные лимиты вызовов, физических попыток, времени, расходов и ручного труда приемлемы после измерения пилота?
10. Какие гарантии выбранных хранилищ нужны для квитанций, retention и условной публикации? Проверяются сбой между записью и подтверждением, параллельное закрытие и конкурирующий релиз.

### 5.1. Способы обнаружить неизвестные неизвестные

| Слепая зона | Как искать неожиданность | Что сохранить |
|---|---|---|
| Ошибки среди благополучных success | Слепая стратифицированная экспертная выборка, включая строки с полным explained_fraction | Первый контрпример, версии, исправленный разбор и класс ошибки |
| Строки вне словаря признаков | Редкие отпечатки, случайные строки и большой residue в ручной выборке даже без тревоги | Описание без принудительного назначения известной Family и фильтр, скрывший наблюдение |
| Зависимость от подготовки снимка | Повтор на другом экспорте или holdout, не участвовавшем в построении гипотез | Разница экспортов и минимальная пара строк |
| Неучтённое значение для потребителя | Прослеживание реального запроса от результата до RAW, включая ручные исправления | Решение потребителя, которое изменилось бы при другом разборе |
| Новая комбинация отказов | Прерывания в разных точках, изменение порядка сообщений и сравнение с последовательным расчётом | Минимальная последовательность, нарушенный инвариант и новая проверка |

Подтверждённая неожиданность пополняет корпус или контракт и превращается в повторяемую проверку. Частота и состав слепого контроля задаются политикой пилота.

## 6. Итоги архитектурного ревью

Три контура сохраняются: для одной строки можно независимо показать предложение агента, подтверждение валидатора и фактически исполненный Production-маршрут. Независимые Format, Source и Event позволяют выдать полезный структурный результат, не выдавая догадку за знание. Основной риск — принять успешный разбор за доказательство смысла или потерять связь проверенного результата с тем, что реально исполнилось после повтора, релиза или отката.

| Пункт ревью | Разрешение в актуальной модели |
|---|---|
| 1. Граница записи судеб и знаменатели coverage | Добавлены immutable DatasetManifest и ResearchScope. Research, dataset и Production coverage имеют собственные знаменатели; пример 2/3 и 799/1 000 зафиксирован |
| 2. Извлечение принималось за нормализацию и семантику | Введены RawSpan, TransformRef и SemanticRoleMapping. `00443 → 443` доказывает преобразование, но не роль `destination.port`. Семантическая неопределённость не отменяет `covered` |
| 3. Любое совпадение вне Population могло стать FP | Отчёт разделяет известные negatives и unlabeled matches. FP считается только на достоверно отрицательной части; неразмеченное совпадение исследуется |
| 4. Единый ParserVersion.status конфликтовал с несколькими маршрутами | Разведены ParserValidationStatus, исторические ParserReleaseStage и фактическая роль в DispatchAssignment/DispatchRoute |
| 5. Эфемерный Workspace не обеспечивал объяснимость закрытия | Добавлены immutable итог исследования, квитанция закрытия, долговечные зависимости, проверка доступа и `raw_expired` |
| 6. Incident и релизные доказательства теряли связи | Incident допускает несколько Research и ReleaseDecision; Evidence допускает DispatchRef. Добавлены dispatch comparison, точка активации, ExecutionRecord и коррекция выданных результатов |

Сильные решения прежней модели не меняются: `propose ≠ commit`, `validated ≠ published`, пересекающиеся Population при непересекающихся судьбах, долговечная доказательная опора, явные приоритеты и `ambiguous`, версионированный rollback без переписывания истории.

## 7. Приёмка пилота

До первого сквозного прогона согласуются четыре вещи: адресация RAW и ResearchScope, смысл `covered`, доказательства для каждого Claim и точка активации DispatchAssignment. Их изменение влияет на идентичность и исторические данные, поэтому они предшествуют наполнению Registry.

Следующие 11 сценариев являются **критериями проверки будущей реализации**, а не отчётом об уже выполненных тестах.

| № | Сценарий приёмки | Наблюдаемый результат |
|---|---|---|
| 1 | Дубликаты текста, пересекающиеся Population, частичное переисследование | У одинаковых строк разные ObservationId. Сумма судеб равна `scope_row_count`. В примере coverage получаются точно 2/3 и 799/1 000 |
| 2 | Два исследования закрываются в обратном порядке на одной строке; после публикации проекции подтверждение потеряно | На пересечении побеждает больший `research_close_seq`. Каждое закрытие получает одну квитанцию, строки вне пересечения сохраняют оба независимых обновления |
| 3 | Кандидат совпал с известным negative и с неразмеченной строкой вне группы | Отчёт показывает один подтверждённый FP и одно `inconclusive` совпадение. Вторая строка не получает отрицательную метку автоматически |
| 4 | Ведущие нули, многобайтовый символ, одинаковые лексемы в разных позициях, невозможная безопасная маска | Exact extraction проходит только на правильных byte spans. Transform валидируется отдельно. При отказе маскирования агент получает только разрешённые признаки |
| 5 | Парсер разбирает две одинаково выглядящие схемы, но роль поля установить невозможно | Структурная судьба остаётся `covered`. Семантика имеет фактический `inconclusive` или `needs_human` со ссылкой на задачу. Выдуманное знание в Registry отсутствует |
| 6 | Общий matcher перехватывает строки специального, на новом примере возникает ничья | Известная ничья блокирует publish. При разных приоритетах смена победителя видна в dispatch comparison. Впервые обнаруженная ничья даёт `ambiguous` с конкурентами |
| 7 | Shadow и canary обрабатывают один снимок, один ответ приходит дважды | В primary lane ровно один исход на назначенную строку. Shadow и повтор не увеличивают coverage. Когорта воспроизводится |
| 8 | Два релиза стартуют от одного assignment; первый активировался, но потерял ответ | Production видит согласованный манифест. Повтор возвращает то же решение по `operation_id`. Второй релиз переоценивается от актуального предшественника |
| 9 | Возврат к ошибке прошёл через два исследования, публикацию и rollback | Incident сохраняет обе попытки и решения. Старый результат доступен по прежней версии. Ретроразбор выдаёт связанную коррекцию или отзыв. Закрытие опирается на контрольную проверку |
| 10 | Workspace очищен, затем истёк разрешённый срок RAW | После очистки объяснимы судьба строки и основание релиза. После истечения видны прежний вердикт и `raw_expired` с ограничением нового прогона |
| 11 | Пустой снимок, незавершённый запуск, смена состава RAW при прежнем парсере | Для пустого знаменателя видны «нет данных» и счётчики. У неполного запуска виден остаток. Изменение смеси само по себе не записывается как доказанная ошибка парсера |

Первый вертикальный прогон должен провести неизвестную строку и её близкого соседа через Discovery, валидацию, shadow, ограниченное назначение и publish, затем повторить сценарий с потерей подтверждения и rollback. После него по измерениям утверждаются численные пороги, stop-guards, retention, объём слепого контроля, canary-допуски и условия эскалации.
