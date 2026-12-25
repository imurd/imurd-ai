**Четвёртая альфа.** Демо при первом запуске, обновление llama.cpp клавишей `u`, понятный список разговоров, агент сам удаляет файлы и запускает тесты.

**Fourth alpha.** A demo on the first start, llama.cpp updates with the `u` key, a clear list of conversations, and the agent deletes files and runs tests by itself.

## Что нового

- **Демо при первом запуске.** Программа предлагает показать, как работает: агент исправляет ошибку в учебном проекте, тесты проверяют его работу, показываются изменённые строки, Enter переносит правки. Около минуты.
- **Обновление llama.cpp** (`u`). Раз в день программа смотрит список релизов llama.cpp; когда есть сборка новее, под моделями появляется строка «Есть новая сборка llama.cpp … · обновить — u». Новая сборка скачивается рядом с прежней, модель запускается на ней на пробу; не запустилась — работает прежняя. Прежнюю программа удаляет только после «да». На RTX 4070 Laptop сборка b13710 даёт около 15 % к скорости ответа.
- **Список разговоров** (Enter). Строка — это дата, ваше первое сообщение и число сообщений; название от модели идёт в конце бледным. Пустые разговоры скрыты. Клавиши, нажатые заранее, больше не попадают в OpenCode пустым сообщением.
- **Агент сам удаляет файлы и запускает тесты.** В копии проекта модель удаляет файлы командой `imurd-rm`, а тесты запускает командой `imurd-check` в песочнице, без вопросов. Чтение (`ls`, `git log` и подобные) тоже без вопросов. В задаче с проверкой (`t`) работает то же самое.
- **Фото без фона** (`f`). Модель выбирается стрелками; программа спрашивает, куда сохранить: по умолчанию папка «без фона» рядом с фото.
- **Чат** (`c`) отвечает на языке вопроса и не вставляет слов из других языков. В списке моделей видны названия, пометки короткие: «best» и «photo».
- **Ключ Exa** в `settings.json` (`"exa_key"`) снимает ограничение бесплатного поиска; когда Exa отказывает, программа говорит об этом простыми словами.
- Пометка «устарела: есть …» ставится только при модели той же семьи и сравнимого размера.
- Исследование (`r`) показывает вопрос один раз.

## What's new

- **A demo on the first start.** The program offers to show how it works: the agent fixes a bug in a demo project, tests check its work, the edited lines are shown, Enter applies the edits. About a minute.
- **llama.cpp updates** (`u`). Once a day the program looks at the list of llama.cpp releases; when a newer build is out, a line "A newer llama.cpp build … is out · update — u" shows under the models. The new build is downloaded beside the old one and the model is started on it as a trial; if it fails, the old one stays in use. The old one is removed only after a yes. On an RTX 4070 Laptop build b13710 answers about 15 % faster.
- **The list of conversations** (Enter). A row is the date, your first message and the count of messages; the title the model gave comes last, dim. Empty conversations are hidden. Keys pressed ahead no longer reach OpenCode as an empty message.
- **The agent deletes files and runs tests by itself.** In the copy of the project the model deletes files with `imurd-rm` and runs the tests with `imurd-check` in the sandbox, without questions. Reading (`ls`, `git log` and the like) needs no question either. The task with checks (`t`) works the same way.
- **Photos without the background** (`f`). The model is picked with the arrows; the program asks where to save, by default a folder "no background" beside the photos.
- **The chat** (`c`) answers in the language of the question without words of other languages. Model names are visible in its list, the marks are short: "best" and "photo".
- **An Exa key** in `settings.json` (`"exa_key"`) lifts the limit of the free search; when Exa refuses, the program says so in plain words.
- The mark "outdated: you have …" is set only for a model of the same family and a comparable size.
- The research (`r`) shows the question once.

## Как обновиться · How to update

Распакуйте архив в новую папку и запустите `imurd.exe`. Скачанные модели можно перенести, скопировав папку `models`.

Unpack the archive into a new folder and start `imurd.exe`. To keep downloaded models, copy the `models` folder.

Подробно: [руководство](https://github.com/imurd/imurd-ai/blob/main/docs/guide.ru.md) · [guide](https://github.com/imurd/imurd-ai/blob/main/docs/guide.md) · [заметки к 0.1.0-alpha.3](https://github.com/imurd/imurd-ai/releases/tag/v0.1.0-alpha.3).
