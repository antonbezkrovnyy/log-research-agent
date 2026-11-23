# Deep Research: непрерывная композиционная индукция грамматик

Ниже находится самодостаточное задание для Deep Research.

```text
Проведи прицельное глубокое исследование prior art для проекта непрерывной композиционной индукции грамматик. Главный вопрос — не как построить большой универсальный парсер, а существует ли уже система или метод, которые последовательно приобретают грамматические фрагменты, переиспользуют их в новых форматах и активно выбирают наблюдения для различения конкурирующих грамматик.

Не стремись подтвердить новизну или работоспособность предложения. Сначала попытайся найти наиболее близкие существующие решения и опровергнуть утверждение о новизне. Если постановка уже исследована, покажи точное соответствие компонентов и сформулируй, какой вклад ещё может остаться.

# 1. Исследуемая гипотеза

Предлагается система, которая:

1. Получает последовательность задач индукции новых форматов по RAW-наблюдениям.
2. Строит исполняемые GrammarSpec без формат-специфических изменений кода.
3. Поддерживает частичное состояние исследования: доказанные части грамматики и Unresolved Regions.
4. Сохраняет несколько конкурирующих кандидатов вместо произвольного выбора первого.
5. Ищет discriminating observations — наблюдения, на которых кандидаты различаются по принятию строки, границам или вложенности.
6. Активно выбирает такие наблюдения из разрешённого Induction pool.
7. После проверки выделяет и сохраняет переиспользуемые Grammar Fragments в версионированной Grammar Library.
8. Переиспользует их в новых комбинациях, новых envelope и новых encoded views.
9. Сохраняет точные RAW spans, decoded-view spans, transform chain и source mapping.
10. Возвращает unknown/ambiguous вместо уверенного ответа при недостатке данных или содержательной неоднозначности.

Центральная эмпирическая гипотеза:

«Переиспользование ранее индуцированных грамматических фрагментов и активный выбор discriminating observations позволяют системе осваивать новые композиционные форматы с меньшим числом наблюдений и LLM-вызовов, не увеличивая долю ложно принятых грамматик».

LLM рассматривается только как один возможный генератор гипотез. Не предполагай, что LLM обязательна. Сравни алгоритмические, нейро-символьные и гибридные решения.

Logstash/Grok и MP SIEM являются практическими baselines для известных форматов, но не предметом исследования. Не предлагай замену SIEM или очередной набор готовых парсеров.

# 2. Главные вопросы новизны

Ответь прямо и с доказательствами:

1. Существуют ли системы continual/lifelong/sequential grammar induction с пополняемой библиотекой грамматик?
2. Существуют ли library-learning методы, которые автоматически выделяют и переиспользуют именно грамматические фрагменты?
3. Насколько близки DreamCoder, library learning и program synthesis with reusable abstractions к этой задаче?
4. Что переносится из program library learning в grammar induction, а что нельзя перенести из-за различий между программами и языками?
5. Есть ли работы по compositional generalization на последовательности parser/grammar induction tasks?
6. Есть ли active grammar learning, где система выбирает наблюдения, различающие конкурирующие грамматики?
7. Есть ли инкрементальный grammar synthesis с partial grammar/sketch/holes, аналогичными Unresolved Regions?
8. Есть ли перенос внутренней грамматики между envelope и encoded representations с сохранением source provenance?
9. Есть ли benchmark, измеряющий forward transfer и sample efficiency между последовательными задачами индукции грамматик?
10. Остаётся ли после обзора новая исследовательская задача или только новая комбинация известных инженерных приёмов?

Не объявляй новизну по отсутствию результатов одного поискового запроса. Ищи по синонимам и смежным областям.

# 3. Обязательные направления поиска

## 3.1. Grammatical inference и query learning

Исследуй:

- identification in the limit;
- positive-only и positive+negative learning;
- Angluin L* и minimally adequate teacher;
- membership и equivalence queries;
- active automata/grammar learning;
- counterexample-guided learning;
- RPNI и другие regular inference methods;
- обобщения на CFG и подклассы CFG;
- построение distinguishing/discriminating strings;
- проверку language и behavioural equivalence;
- теоретические ограничения и неразрешимость ambiguity.

Ответь, какие из этих механизмов могут дать строгую основу активному выбору наблюдений, а какие применимы только при наличии сильного oracle.

## 3.2. Input grammar inference и parser synthesis

Найди и разбери наиболее близкие работы, включая, но не ограничиваясь:

- GLADE;
- Arvada;
- Mimid;
- AUTOGRAM;
- PADS/LearnPADS;
- Microsoft PROSE/FlashFill;
- black-box grammar synthesis;
- parser synthesis from examples;
- protocol reverse engineering;
- Netzob, Discoverer, ReverX и смежные системы;
- новые работы после этих публикаций.

Проверь точные названия, авторов, годы и утверждения по первоисточникам.

Для каждой системы определи:

- требуемый oracle;
- white-box или black-box доступ;
- входные примеры;
- класс выводимой грамматики;
- рекурсию и вложенность;
- captures и parse tree;
- active query selection;
- композицию и reuse;
- continual learning;
- независимый Test;
- false acceptance;
- поддержку ambiguity;
- доступность кода и воспроизводимость.

## 3.3. Library learning и continual program synthesis

Исследуй:

- DreamCoder и последующие работы;
- wake-sleep library learning;
- compression-based abstraction learning;
- anti-unification;
- reusable abstraction discovery;
- lifelong/continual program synthesis;
- transfer learning in inductive programming;
- compositional generalization in program synthesis;
- neural-guided library learning;
- MDL/Bayesian approaches to library construction.

Особенно важно:

- как возникает новая абстракция;
- как доказывается её полезность;
- как избегается раздувание Library;
- как измеряется forward transfer;
- как контролируется утечка будущих задач;
- как сравнивается система с Library и без;
- как вычисляется стоимость поиска и хранения абстракций;
- что аналогично Grammar Fragment, а что принципиально отличается.

## 3.4. Partial programs, sketches и инкрементальный синтез

Найди аналоги Unresolved Regions:

- program sketching;
- holes in synthesis;
- partial grammar refinement;
- incremental grammar induction;
- top-down/bottom-up synthesis;
- constraint-based refinement;
- counterexample-guided inductive synthesis;
- human-in-the-loop и active refinement.

Определи, существует ли уже эквивалентная модель «доказанная часть + неизвестные регионы» и чем она отличается для RAW spans.

## 3.5. Active learning и выбор информативных наблюдений

Исследуй:

- query by committee;
- disagreement-based sampling;
- expected model change;
- information gain;
- version space;
- discriminating/distinguishing examples;
- active learning for grammars;
- diversity sampling;
- structural signatures и clustering;
- grammar-based query generation.

Сравни:

- random sampling;
- first N;
- diversity/bootstrap sampling;
- disagreement-based selection;
- формальные membership/equivalence queries;
- LLM-proposed queries с кодовой проверкой.

Отдельно укажи, где требуется teacher/oracle, которого в предлагаемой задаче нет.

## 3.6. Compositional generalization и benchmark design

Исследуй benchmark для:

- последовательной индукции грамматик;
- новых комбинаций известных компонентов;
- forward transfer;
- sample efficiency;
- library learning;
- program synthesis;
- compositional generalization;
- parser induction;
- protocol format inference.

Проверь, применимы ли выводы из SCAN/COGS/CFQ и других compositional benchmarks, не смешивая semantic parsing с индукцией синтаксических грамматик RAW-строк.

Определи корректные разбиения:

- новые строки;
- новые комбинации известных фрагментов;
- новый envelope;
- новый фрагмент;
- новое encoded representation;
- новые seed и маркеры;
- полностью новая структурная схема.

Объясни, какие разбиения действительно проверяют transfer, а какие допускают запоминание.

## 3.7. Log parsing и смежные практические области

Кратко исследуй Drain/LogPai и современные log parsing methods, включая LLM-based подходы.

Не смешивай:

- template mining;
- кластеризацию сообщений;
- variable extraction;
- построение полной исполняемой грамматики;
- parse tree с точными границами;
- перенос грамматических фрагментов.

Определи, существует ли в log parsing уже измеряемый cross-format transfer, аналогичный предложенному.

## 3.8. Encoded views и provenance

Найди работы по:

- nested encoded input parsing;
- escaped/encoded payload inference;
- dynamic taint tracking;
- source maps;
- data provenance;
- grammar reuse через decoding transformations;
- Base64/URL/backslash offset mapping.

Определи, есть ли готовые модели RAW/view spans и source mapping либо это придётся проектировать самостоятельно.

# 4. Критика предлагаемой гипотезы

Попытайся опровергнуть или ослабить её по следующим направлениям:

- Library может не давать transfer на действительно новых форматах;
- переиспользование может увеличивать поиск, а не сокращать его;
- стоимость управления Library может превышать выгоду;
- active selection может требовать слишком много исполнений кандидатов;
- discriminating observations могут отсутствовать в доступном pool;
- система может подменять обобщение запоминанием маркеров;
- reuse может повышать false acceptance;
- ambiguity может делать поиск вычислительно непрактичным;
- простой retrieval + LLM может оказаться не хуже сложной Library;
- ручной Grok может оказаться дешевле всей системы;
- эффект может исчезать при включении полной стоимости LLM, инструментов и генерации queries.

Найди published negative results и ограничения похожих методов.

# 5. Минимальный эксперимент для проверки

Оцени предлагаемый минимальный дизайн:

Генератор собирает форматы из quoted string, escaped string, key-value pair, repeated list, fixed-width field и nested region. Маркеры случайны.

Последовательность:

A = header + quoted payload
B = новый header + тот же quoted payload
C = header + repeated(key-value)
D = новый envelope + escape(известный payload)
E = новая комбинация известных фрагментов
F = известные фрагменты + один новый фрагмент

Baselines:

- B0: Logstash/Grok там, где применимо;
- B1: индукция каждого формата с нуля;
- B2: Library без active sampling и incremental state;
- B3: Library + active sampling + Unresolved.

Дополнительные ablations отключают active sampling, Unresolved, cross-view reuse и пополнение Library.

Метрики:

- exact observable parse match;
- field span precision/recall/F1;
- negative acceptance;
- false grammar acceptance;
- correct unknown/ambiguous;
- число Induction-наблюдений;
- LLM-вызовы;
- общая стоимость;
- фактический reuse;
- forward transfer;
- source mapping accuracy.

Вопросы:

1. Достаточно ли этого эксперимента для быстрого опровержения гипотезы?
2. Нет ли в нём скрытой утечки через общие фрагменты?
3. Как разделить полезный reuse и запоминание benchmark?
4. Какие ещё baselines обязательны?
5. Нужен ли retrieval-only baseline поверх той же Library?
6. Нужен ли oracle upper bound?
7. Как учесть стоимость active selection?
8. Какие статистические сравнения уместны при одинаковых задачах и seed?
9. Какие минимальные численные критерии стоит зафиксировать после pilot?
10. Какой ещё более простой эксперимент может дать ответ раньше?

# 6. Требуемые практические результаты

На основании литературы предложи:

1. Наиболее близкую существующую постановку задачи и точное отличие от неё.
2. Вердикт по новизне:
   - уже решено;
   - частично исследовано;
   - потенциально новая комбинация;
   - потенциально новый метод;
   - недостаточно данных.
3. Минимальный набор механизмов, необходимый для проверки центральной гипотезы.
4. Что из предложенного можно удалить до первого эксперимента.
5. Нужна ли собственная GrammarSpec на первом этапе или можно использовать существующий инструмент.
6. Нужна ли LLM на первом этапе.
7. Как реализовать B1/B2/B3 с минимальным дублированием логики.
8. Как измерить фактический, а не декларируемый reuse.
9. Как доказать forward transfer, исключив утечку будущих задач.
10. Какие результаты должны привести к остановке проекта.
11. Какие результаты оправдывают расширение исследования.
12. Какая научная формулировка вклада будет честной после обзора.

# 7. Требования к источникам

- Приоритет: первоисточники, peer-reviewed papers, ACM/IEEE/USENIX/PLDI/OOPSLA/ICML/ICLR/NeurIPS/ICSE/FSE/ACL, официальная документация и репозитории.
- Проверяй названия, авторов, годы и содержание по первоисточникам.
- Используй DOI, arXiv или устойчивые URL.
- Не выдумывай источники и не ссылайся на непроверенные публикации.
- Для ключевых выводов указывай страницу/раздел или короткую цитату.
- Отделяй результаты авторов от собственной интерпретации.
- Для численных результатов указывай benchmark и условия.
- Для open-source проектов указывай код, воспроизводимость и поддерживаемость.
- Ищи последующие работы, критикующие или улучшающие исходные методы.
- Включай отрицательные результаты и теоретические ограничения.

# 8. Формат отчёта

1. Executive summary: главный вердикт о новизне и жизнеспособности гипотезы.
2. Карта терминов и смежных областей.
3. Таблица 10–15 наиболее близких работ:
   Work | Task | Sequential learning | Library/reuse | Active queries | Partial state | Grammar class | Parse tree/spans | Encoded views | Evaluation | Limitations.
4. Подробный разбор 5–8 работ, наиболее близких к предложению.
5. Матрица соответствия:
   компонент предложения → существующий аналог → точное отличие → источник.
6. Теоретические ограничения.
7. Анализ Library learning применительно к грамматикам.
8. Анализ active disambiguation и необходимого oracle.
9. Анализ continual/compositional benchmark.
10. Критика минимального эксперимента.
11. Исправленный минимальный эксперимент с критериями остановки.
12. Честная формулировка возможного исследовательского вклада.
13. Открытые вопросы.
14. Аннотированная библиография.

В конце добавь отдельный раздел:

«Решение по проекту»

Дай одну из рекомендаций:

- прекратить: задача уже решена или эксперимент заведомо нежизнеспособен;
- переформулировать: указать точную новую гипотезу;
- провести минимальный эксперимент: описать его в 5–10 шагах;
- развивать полный прототип: только если этому есть убедительные основания.

Главный критерий исследования — не объём архитектуры, а наличие доказанного переноса знаний между форматами при контролируемом false acceptance. Если литература показывает, что этот эффект уже получен или что предложенный способ его не измеряет, сделай это центральным выводом.
```
