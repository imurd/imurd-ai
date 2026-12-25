**Третья альфа.** Фото: модель описывает их в чате, а клавиша `f` убирает фон.

**Third alpha.** Photos: the model describes them in the chat, and the `f` key removes the background.

## Что нового

- **Описание фото в чате** (`c`). Модели с пометкой «видит фото» в списке (Qwen4, Qwen3.x, Gemma 4) понимают картинки: что на снимке, текст на нём, ошибку на скриншоте. В списке чата выберите строку «(photo)» и прикрепите картинку скрепкой. Обычная строка остаётся без файла для картинок: с ним текст на 8 ГБ видеопамяти идёт примерно на 20 % медленнее, а OpenCode работает на обычной. Если у скачанной модели этого файла нет, при открытии чата программа предложит его докачать (0,5–1 ГБ).
- **Фото без фона** (`f`). Модели rembg и та же обработка, что у него: рядом с каждым фото появляется PNG с прозрачным фоном. По умолчанию RMBG 2.0 от BRIA, её лицензия — **только некоммерческое использование**. Для коммерческих фото и слабых ПК есть BiRefNet lite с лицензией MIT. Модель скачивается один раз, нужно около 6–7 ГБ свободной памяти. Фото никуда не уходят.
- Архив вырос до 58 МБ: в нём onnxruntime, numpy и Pillow для фото.

## What's new

- **Photos in the chat** (`c`). Models marked "reads photos" (Qwen4, Qwen3.x, Gemma 4) understand pictures: what is in a photo, the text on it, the error on a screenshot. Pick the "(photo)" entry in the chat's list and attach a picture with the paper clip. The plain entry stays without the picture file: with it, text is about 20 % slower on 8 GB of video memory, and OpenCode works on the plain one. When a downloaded model lacks the file, opening the chat offers to download it (0.5–1 GB).
- **Photos without the background** (`f`). The models of rembg with its processing: beside each photo comes a PNG with a transparent background. The default is RMBG 2.0 by BRIA, licensed for **non-commercial use only**. For commercial photos and weak PCs there is BiRefNet lite, MIT. A model is downloaded once and needs about 6–7 GB of free memory. The photos go nowhere.
- The archive is 58 MB now: it carries onnxruntime, numpy and Pillow for the photos.

## Как обновиться · How to update

Распакуйте архив в новую папку и запустите `imurd.exe`. Скачанные модели можно перенести, скопировав папку `models`. На Linux удаление фона работает начиная с glibc 2.28.

Unpack the archive into a new folder and start `imurd.exe`. To keep downloaded models, copy the `models` folder. On Linux background removal needs glibc 2.28 or newer.

Подробно: [руководство](https://github.com/imurd/imurd-ai/blob/main/docs/guide.ru.md) · [guide](https://github.com/imurd/imurd-ai/blob/main/docs/guide.md) · [заметки к 0.1.0-alpha.1](https://github.com/imurd/imurd-ai/releases/tag/v0.1.0-alpha.1).
