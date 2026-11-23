# Log Research Agent

Исследование автоматического парсинга, нормализации и семантического маппинга сырых логов.

Все прежние подходы рассматриваются как **гипотезы**, а не как подтверждённое production-решение. Ветка `main` намеренно нейтральна: здесь находятся общие входные логи, зависимости, концептуальная архитектура и эта карта исследования.

## Ветки

### Общая реализация агентского подхода

| Ветка | Содержимое |
|---|---|
| `hypothesis/agentic-parser-registry` | Пакет `log_research`: ReAct-агент, Parser/Grok Registry, вложенные парсеры, Evidence, Family policy, качество извлечения и маппинг MP SIEM. Общий родитель для соответствующих экспериментов. |

### Эксперименты с Parser Registry

| Ветка | Проверяемый подход / сохранённые артефакты |
|---|---|
| `hypothesis/incremental-reuse-baseline` | Последовательное переиспользование ParserSpec и Grok; отчёты 001–007 и baseline-прогоны. |
| `hypothesis/full-cisco-clean-runs` | Пять чистых прогонов полного Cisco-файла и отчёт 008. |
| `hypothesis/family-code-policy` | Кодовая Family policy, negative checks и автоматическое расширение; прогон A из отчёта 009. |
| `hypothesis/family-llm-policy` | Выбор Family strategy моделью без строгих кодовых ограничений; прогон B из отчёта 009. |
| `hypothesis/hybrid-negative` | Негативный результат ранней гибридной Family policy. |
| `hypothesis/structural-coherence-no-scope` | Structural anchors без предварительного разделения residual Population. |
| `hypothesis/structural-coherence` | Structural anchors и разделение Population; Cisco и EDR/AV, отчёт 010. |
| `hypothesis/semantic-mapping-baseline` | Независимый EventSemanticProfile и baseline SemanticRoleMapping без family-specific подсказок; отчёт 011. |
| `hypothesis/mp-siem-8-semantic-mapping` | Переосмысление события по правилам MP SIEM 8.0, transforms и исполнение MappingProposal; отчёт 012. |
| `hypothesis/all-files-quality-gates` | Общий all-files Registry, offline quality analysis и capture/quality gates; отчёт 013. |
| `hypothesis/quality-recheck` | Повторная проверка качества, overlap/catch-all analysis и зафиксированная остановка подхода; отчёт 014. Наследует negative corpus ветки all-files. |

### Индукция грамматик

| Ветка | Содержимое |
|---|---|
| `hypothesis/continual-grammar-induction` | Самостоятельный алгоритмический прототип GrammarSpec, dev/sealed benchmark, исследовательские RFC и обзоры prior art. Не зависит от агентского Parser Registry. |

### Исторические прототипы

| Ветка | Содержимое |
|---|---|
| `legacy/initial-log-agent` | Исходная пятикоммитная история recognize/interpret и Temporal workflow. |
| `legacy/temporal-react-agent` | Поздний упрощённый Temporal + LangGraph ReAct-прототип с незакоммиченными ранее изменениями. |

## Границы воспроизводимости

Ветки экспериментов сохраняют фактически найденные отчёты, Registry, events и результаты. Для ранних запусков в рабочем каталоге не осталось отдельных исторических версий кода, поэтому общий код агентского подхода находится в `hypothesis/agentic-parser-registry` в **последнем сохранённом состоянии**. Наследование кода экспериментальной веткой не означает, что именно эта ревизия использовалась во время старого прогона.

Отчёты являются первичным источником условий и выводов каждого эксперимента. Полное RAW coverage, статус `candidate` и формально валидный mapping не считаются доказательством производственного качества.

## Работа с репозиторием

```bash
git switch hypothesis/agentic-parser-registry
uv sync
```

Крупные JSON-артефакты хранятся в Git LFS. После клонирования:

```bash
git lfs install
git lfs pull
```

Секреты и локальное окружение не версионируются: `.env`, `.venv/`, `__pycache__/` и `tools/temporal.exe` исключены через `.gitignore`.
