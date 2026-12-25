**Вторая альфа.** Поиск в интернете в чате, проверки проекта в песочнице без вопроса, меньше подтормаживаний.

**Second alpha.** Web search in the chat, project checks in the sandbox without a question, less lag.

## Что нового

- **Поиск в интернете в чате** (`c`). Чат в браузере ищет и читает страницы через Exa, без ключа. Перед каждым запросом чат спрашивает «Allow». Поиск включается и выключается в настройках чата, раздел MCP.
- **Проверки проекта без вопроса.** В OpenCode модель сама запускает тесты и линтеры проекта командой `imurd-check`. imurd выполняет их в песочнице, без сети и без доступа к вашим личным файлам. Список проверок берётся из вашей папки, и модель не может его изменить. Где песочница недоступна, команда ничего не запускает. Проверки Node.js на Windows пропускаются.
- **Меньше подтормаживаний.** Кеш запросов в оперативке ограничен по её объёму: 64 МБ на каждый ГБ, а не 8 ГБ на любом компьютере.
- **Правила imurd для модели в OpenCode.** Отвечать на языке человека, черновые скрипты класть во временную папку, а не в проект. Настоящий расход памяти модели смотреть в журнале llama-server, а не по размеру файлов.

## What's new

- **Web search in the chat** (`c`). The browser chat searches and reads pages through Exa, without a key. It asks "Allow" before each request. Turn it on or off in the chat's settings, MCP section.
- **Project checks without a question.** In OpenCode the model runs the project's tests and linters itself with the command `imurd-check`. imurd runs them in a sandbox, without network and without access to your personal files. The list of checks comes from your folder, and the model cannot change it. Where the sandbox is not available, the command runs nothing. Node.js checks on Windows are skipped.
- **Less lag.** The prompt cache in RAM is limited by its size: 64 MB per GB, not 8 GB on any computer.
- **imurd's rules for the model in OpenCode.** Answer in the person's language and keep scratch scripts in the temporary folder, not in the project. Read the model's real memory use in the llama-server log, not from the file sizes.

## Как обновиться · How to update

Распакуйте архив в новую папку и запустите `imurd.exe`. Скачанные модели можно перенести, скопировав папку `models`.

Unpack the archive into a new folder and start `imurd.exe`. To keep downloaded models, copy the `models` folder.

Что нужно, чего ждать от альфы и всё остальное — в [заметках к 0.1.0-alpha.1](https://github.com/imurd/imurd-ai/releases/tag/v0.1.0-alpha.1) и в [руководстве](https://github.com/imurd/imurd-ai/blob/main/docs/guide.ru.md) · [guide](https://github.com/imurd/imurd-ai/blob/main/docs/guide.md).
