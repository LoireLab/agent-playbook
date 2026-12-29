# Как я работаю с агентами

**[Скачать интерактивное руководство](https://github.com/LoireLab/agent-playbook/releases/download/v3.1.0/agent-playbook.html)** · **[Скачать набор ZIP](https://github.com/LoireLab/agent-playbook/releases/download/v3.1.0/agent-playbook.zip)** · [Релиз v3.1.0](https://github.com/LoireLab/agent-playbook/releases/tag/v3.1.0)

Для знакомства достаточно HTML-файла. Сохраните его и откройте в браузере. Внутри есть двенадцать интерактивных примеров, выбор модулей и полный ZIP. Всё работает офлайн.

Когда агент пишет «готово», я хочу за минуту увидеть, **что изменилось и на каком примере это проверить**. Поэтому стараюсь передавать вместе с задачей один конкретный случай. Он же служит проверкой в конце.

Внутри — 10 модулей, 52 навыка, 6 шаблонов, [мой порядок работы](METHOD.md), [два разбора из практики](CASES.md) и [упражнение на пять минут](PRACTICE.md). Подойдёт для кода, документов, аналитики и интерфейсов. Инструкции написаны в Markdown. Карточки и отчёты открываются в браузере без установки.

## Computer Vision

В версии 3.1 появился независимый [модуль CV](modules/cv.md). Попробуйте [оптический поток](demo/cv-flow.html), [разницу RGBA](demo/cv-still.html) и [сравнение силуэтов](demo/cv-surface.html). Для своих замеров проверьте среду командой `python playbook.py cv doctor`. После установки зависимостей запустите `python playbook.py cv demo`. Модуль Visual работает и без OpenCV.

## Установка

Из папки с этим файлом запустите `python install.py` и выберите модули по номерам или именам. Для начала достаточно Core, Review и QA. Только предпросмотр — `python install.py --target "../my-project" --modules core review qa`. Замените путь своим. Для записи добавьте `--apply`.

[Пошаговая установка и обновление](INSTALL.md) · [Модули и команды](MODULES.md) · [Границы набора](SCOPE.md)

## Попробуйте инструменты

1. Откройте [интерактивную приёмку](demo/review.html). Выберите формулировку, предложите свою и исключите одну строку из группового решения. Скачайте решения в JSON и Markdown.
2. Сравните [ошибку в выгрузке](demo/failure.html) с [результатом после исправления](demo/report.html). В успешном отчёте нажмите «Сравнить с run.json» и выберите [before.json](demo/before.json).
3. Для своего прогона распакуйте архив, откройте терминал в папке с `qa.json` и выполните команды. Первая запускает четыре проверки на учебных данных. Вторая показывает работу очереди во временном репозитории, включая ожидаемый отказ и исправление.

```sh
python qa/qa.py run full
python -X utf8 demo/queue_demo.py
```

Понадобятся Python 3.11+ и для очереди Git 2.30+. Для сборки новых страниц карточек и проверки экспортированных решений нужен Node.js 20+. Основной набор работает со стандартной библиотекой. Дополнительные функции и зависимости описаны в [каталоге модулей](MODULES.md).

[Правила тестирования](TESTING.md) · [Собрать свою колоду](review-deck/README.md) · [Подключить QA и очередь](qa/README.md) · [Что не вошло и почему](SCOPE.md)

Откройте [визуальную студию](visual/studio.html), [первый просмотр](demo/screen.html), [матрицу](demo/matrix.html), [шкалу событий](demo/timeline.html), [циклы памяти](demo/memory.html) и [панель проектов](demo/dashboard.html). Интерактивные примеры работают без сети.

Для самопроверки распакованного комплекта запустите `python playbook.py doctor`, `python -X utf8 tests/test_playbook.py` и `python -X utf8 qa/test_qa.py`. Тесты установки используют временные каталоги.

## Начните с одного запроса

> Прочитай правила проекта. Задача — [что нужно человеку]. Найди, где задано требование, где принимается решение и кто использует результат. Покажи одну проверку, которая поймает ошибку, и одно свойство, которое важно сохранить. Пока ничего не меняй.

Например, «при выгрузке заказов должны сохраняться выбранные фильтры». Хороший первый ответ покажет, кто вычисляет отбор, где его получает экспорт и на каких трёх строках видно расхождение. После этого проще поручить исправление. Если задача уже ясна, можно сразу разрешить правку и проверку вместе.

## Как использовать

1. **В обычном чате.** Откройте один навык ниже. Вставьте инструкцию и свой запрос. Приложите обезличенный пример. Если у агента нет доступа к проекту, он может разобрать только переданные материалы.
2. **В проекте с файловыми навыками.** Распакуйте ZIP. Можно запустить `python install.py` или вручную скопировать выбранную папку из `skills/` в каталог навыков вашего агента. Например, если он читает `.agents/skills/`, у вас получится `.agents/skills/trace-bug/SKILL.md`. Сохраните имеющиеся файлы. Для явного вызова попросите прочесть этот файл и выполнить ваш запрос. Если клиент поддерживает вызов по имени, можно написать `$trace-bug`. При вызове укажите свою задачу. Последний раздел навыка содержит только пример.
3. **Для команды.** Сверьте [пример общих правил](templates/AGENTS.md) с действующими инструкциями и добавьте только нужное. Внесите одну реальную задачу в [карту проекта](templates/CODEMAP.md). Не копируйте примеры как факты о своём проекте. Проверьте процедуру с чистого чата.

### Запрос для первого знакомства с вашим проектом

> Изучи мои существующие инструкции, карту и проверки. Предложи маленькое дополнение для работы с агентами. Возьми один повторяющийся запрос, проследи его до источника и проверь, что указанные пути существуют. Отдельно пометь команды, которые нашёл, но не запускал. Покажи текст для вставки и одну строку карты. Пока не меняй файлы и не переноси правила из чужого проекта.

### Готовые связки

- **Принимаем изменения** → `interactive-review` готовит карточки, `qa-automation` подтверждает результат, `batch-checks` проверяет несколько изменений вместе.

- **Упал тест после правки** → `regression-ab` устанавливает, когда появился сбой. Если нужен ремонт, `trace-bug` находит причину, затем `replay-check` проверяет результат.
- **Два ревьюера спорят** → `judge-findings` разбирает доводы. Если есть поручение исправлять, `review-and-fix` ведёт весь цикл.
- **Выбираем оформление** → `visual-comparison` готовит сопоставимые варианты. Для проверки первого впечатления дайте их новому наблюдателю с `blind-walkthrough`.
- **Проверяем новую идею** → `paired-experiment` сравнивает варианты на одних входах. `save-decision` сохраняет вывод, в том числе полезный отказ.

## Выбор навыка

| Модуль | Задача | Файл с инструкцией |
| --- | --- | --- |
| Core | Найти вход в задачу | [map-task](skills/map-task/SKILL.md) |
| Core | Воспроизвести и исправить сбой | [trace-bug](skills/trace-bug/SKILL.md) |
| Core | Проследить состояние от создания до сброса | [state-lifecycle](skills/state-lifecycle/SKILL.md) |
| Core | Познакомиться с проектом | [project-onboarding](skills/project-onboarding/SKILL.md) |
| Core | Управлять объёмом контекста | [context-management](skills/context-management/SKILL.md) |
| Core | Проверить основание вывода | [evidence-first](skills/evidence-first/SKILL.md) |
| Core | Выбрать минимальную полную правку | [minimal-change](skills/minimal-change/SKILL.md) |
| Core | Остановить бесполезные повторы | [stop-retry](skills/stop-retry/SKILL.md) |
| Agents | Передать работу другой сессии | [task-handoff](skills/task-handoff/SKILL.md) |
| Agents | Разделить работу между исполнителями | [agent-orchestrator](skills/agent-orchestrator/SKILL.md) |
| Agents | Провести независимую приёмку | [independent-review](skills/independent-review/SKILL.md) |
| Agents | Проверить очередь задач | [backlog-management](skills/backlog-management/SKILL.md) |
| Review | Проверить изменения по правилам проекта | [contract-review](skills/contract-review/SKILL.md) |
| Review | Разобрать спорные замечания | [judge-findings](skills/judge-findings/SKILL.md) |
| Review | Провести ревью с исправлениями | [review-and-fix](skills/review-and-fix/SKILL.md) |
| Review | Принять изменения по карточкам | [interactive-review](skills/interactive-review/SKILL.md) |
| Review | Превратить замечание в правило | [owner-feedback](skills/owner-feedback/SKILL.md) |
| QA | Установить, когда появился сбой | [regression-ab](skills/regression-ab/SKILL.md) |
| QA | Сохранить и повторить проверку | [replay-check](skills/replay-check/SKILL.md) |
| QA | Автоматизировать проверку и отчёт | [qa-automation](skills/qa-automation/SKILL.md) |
| QA | Проверить несколько изменений одной очередью | [batch-checks](skills/batch-checks/SKILL.md) |
| QA | Оценить готовность к выпуску | [release-readiness](skills/release-readiness/SKILL.md) |
| QA | Проверить сценарии разных пользователей | [test-personas](skills/test-personas/SKILL.md) |
| QA | Разобрать нестабильный тест | [test-investigation](skills/test-investigation/SKILL.md) |
| Visual | Показать варианты в равных условиях | [visual-comparison](skills/visual-comparison/SKILL.md) |
| Visual | Проверить первый проход без подсказок | [blind-walkthrough](skills/blind-walkthrough/SKILL.md) |
| Visual | Задать визуальное направление | [art-director](skills/art-director/SKILL.md) |
| Visual | Собрать варианты рядом | [visual-variants](skills/visual-variants/SKILL.md) |
| Visual | Найти изменение кадра | [visual-regression](skills/visual-regression/SKILL.md) |
| Visual | Оценить визуальные варианты | [visual-judge](skills/visual-judge/SKILL.md) |
| Visual | Проверить интерфейс | [ui-audit](skills/ui-audit/SKILL.md) |
| Visual | Вести библиотеку референсов | [reference-library](skills/reference-library/SKILL.md) |
| Visual | Измерить движение и свет | [motion-analysis](skills/motion-analysis/SKILL.md) |
| Visual | Разобрать анимацию по фазам | [animation-review](skills/animation-review/SKILL.md) |
| Visual | Проверить камеру | [camera-review](skills/camera-review/SKILL.md) |
| Visual | Проверить ресурсы и связи | [asset-validation](skills/asset-validation/SKILL.md) |
| Performance | Проверить ускорение | [perf-check](skills/perf-check/SKILL.md) |
| Performance | Сравнить варианты попарно | [paired-experiment](skills/paired-experiment/SKILL.md) |
| Performance | Поставить контролируемый эксперимент | [experiment-sandbox](skills/experiment-sandbox/SKILL.md) |
| Performance | Измерить удержание памяти | [memory-investigation](skills/memory-investigation/SKILL.md) |
| Performance | Развести параллельные сеансы | [multi-session](skills/multi-session/SKILL.md) |
| Knowledge | Сохранить урок для следующей задачи | [save-decision](skills/save-decision/SKILL.md) |
| Knowledge | Поддерживать историю решений | [decision-memory](skills/decision-memory/SKILL.md) |
| Knowledge | Улучшить повторяемую процедуру | [skill-evolution](skills/skill-evolution/SKILL.md) |
| Knowledge | Ограничить технический долг | [technical-debt](skills/technical-debt/SKILL.md) |
| Knowledge | Найти основание в коде и логах | [local-search](skills/local-search/SKILL.md) |
| Dashboard | Оценить затраты на результат | [agent-efficiency](skills/agent-efficiency/SKILL.md) |
| Installer | Проверить установку | [toolkit-doctor](skills/toolkit-doctor/SKILL.md) |
| CV | Измерить движение и проверить гипотезу | [computer-vision](skills/computer-vision/SKILL.md) |
| CV | Проверить плавность интерфейса | [cv-ui-timing](skills/cv-ui-timing/SKILL.md) |
| CV | Проверить цикл и движение по точкам | [cv-animation](skills/cv-animation/SKILL.md) |
| CV | Проверить изображения и поверхности | [cv-frame-diff](skills/cv-frame-diff/SKILL.md) |

У каждого навыка есть собственный пример запроса. Для первой недели я бы взял [разбор задачи](skills/map-task/SKILL.md), [поиск причины сбоя](skills/trace-bug/SKILL.md) и [проверку результата](skills/replay-check/SKILL.md). Остальные удобно добавлять, когда такой случай действительно возникает.

## Что держать рядом с работой

| Шаблон | Для чего он нужен |
| --- | --- |
| [AGENTS.md](templates/AGENTS.md) | Короткие правила, общие для задач |
| [CODEMAP.md](templates/CODEMAP.md) | Вопрос человека → источник → потребители → проверка |
| [CHECKS.md](templates/CHECKS.md) | Какую проверку запускать и какой вывод она позволяет |
| [DECISIONS.md](templates/DECISIONS.md) | Почему вариант приняли или отвергли, когда вернуться |
| [HANDOFF.md](templates/HANDOFF.md) | Как продолжить без истории разговора |
| [SKILL.example.md](templates/SKILL.example.md) | Заполненный пример своего навыка для проверки выгрузки |

## Перенос в другой проект

Сохраните свои команды, требования к данным, правила публикации и обязательные проверки. У меня есть привычка отвечать кратко и начинать с самого простого полного решения. На неё повлияли Caveman и Ponytail. Их установка не требуется. В наборе нет сторонних пакетов навыков и игровых файлов. Запуск тестов начинается по вашей команде.

Перед отправкой своих примеров другим людям проверьте содержимое логов, снимков и ссылок. Из архива достаточно передать выбранные файлы.
