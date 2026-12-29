# Review · решения по карточкам

Откройте `demo/review.html`. Для собственной колоды нужен Node.js 20+. Из распакованного набора попробуйте следующий маршрут.

```sh
python playbook.py review check demo/deck.json
python playbook.py review build demo/deck.json my-review.html
python playbook.py review plan demo/deck.json decisions.json
```

Перед последней командой откройте `my-review.html`, примите решения и сохраните JSON как `decisions.json`. Для таблицы используйте `review from-md --title "Раунд" --out deck.json demo/changes.md`. Из установленного проекта пример проверки — `python .agent-playbook/playbook.py review check .agent-playbook/demo/deck.json`.

Храните номер раунда и исходный текст. Для группы проверьте отдельные исключения. Сверьте список изменений с текущей версией вручную. Отложенные вопросы не разрешают замену. Инструкция по формату и импорту лежит в `review-deck/README.md`.
