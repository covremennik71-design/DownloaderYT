# YouTube Downloader

[Русская версия](#русский) · [English](#english)

---

## Русский

### О проекте

YouTube Downloader — настольное приложение на Python/Tkinter в стиле терминала для получения информации о видео YouTube и сохранения видео или аудио. Приложение проверяет ссылку, получает метаданные через `yt-dlp`, показывает доступные качества и скачивает выбранный формат. Для объединения видео и аудио и извлечения MP3 используется FFmpeg.

### Возможности

- строгая проверка ссылок YouTube (`youtube.com`, `youtu.be`, `m.youtube.com`, `music.youtube.com`, Shorts, embed, live);
- получение названия, канала, длительности и доступных качеств видео;
- выбор качества: от 144P до 4K, `BEST_QUALITY` и `AUDIO_ONLY_MP3`;
- выбор папки для сохранения;
- отображение прогресса и скорости загрузки, кнопка отмены;
- окно настроек с возможностью сохранить YouTube API-ключ и качество по умолчанию;
- сохранение настроек в `config.json` рядом со скриптом или exe;
- скрытый запуск на Windows через `RD.vbs`;
- сборка автономного EXE через PyInstaller (`Downloader.spec`).

### Требования

- Windows 10/11 для запуска через `RD.vbs` (сам `downloader.py` можно запускать на любой ОС с Python и Tkinter);
- Python 3.10+ с Tkinter (в установщике с python.org входит по умолчанию);
- для `RD.vbs`: `pythonw.exe` должен быть доступен в `PATH`;
- FFmpeg — необязателен для обычной загрузки одним потоком, но нужен для объединения видео и аудио в максимальном качестве и для `AUDIO_ONLY_MP3`.

### Установка и запуск

```powershell
git clone <URL-репозитория>
cd <папка-репозитория>
python -m pip install -r requirements.txt
python downloader.py
```

Либо после установки зависимостей дважды щёлкните по `RD.vbs` — приложение запустится без окна консоли.

Важно для `RD.vbs`:

- зависимости должны быть установлены в тот же Python, чей `pythonw.exe` есть в `PATH` (команда `python -m pip install -r requirements.txt` подходит, если `python` и `pythonw` из одной установки);
- если зависимости ставились в виртуальное окружение, `RD.vbs` его не активирует — запускайте через `python downloader.py` из активированного окружения;
- если `pythonw.exe` не найден, `RD.vbs` покажет сообщение об ошибке; ошибки самого приложения при этом всё равно не видны, так как запуск идёт без консоли;
- папка проекта должна быть доступна для записи: приложение создаёт `downloads/` и сохраняет `config.json` рядом с собой.

### Использование

1. Вставьте ссылку на видео YouTube в поле `URL_INPUT`.
2. Нажмите `[ GET_INFO ]`, чтобы получить название, канал, длительность и список качеств.
3. Выберите качество и при необходимости папку сохранения.
4. Нажмите `[ START_DL ]` для начала загрузки; `[ ABORT ]` останавливает текущую загрузку.
5. Кнопка `[SETTINGS]` открывает настройки API-ключа и качества по умолчанию.

### Конфигурация

Настройки хранятся в `config.json` в корне проекта (для exe — рядом с exe):

| Параметр | Назначение |
|---|---|
| `youtube_api_key` | API-ключ YouTube; по умолчанию пустой. Хранится в открытом виде, не коммитьте его |
| `default_quality` | Качество по умолчанию, например `BEST_QUALITY` или `1080P` |
| `download_path` | Папка загрузки. По умолчанию `downloads` — относительный путь, который разрешается от папки скрипта/exe и работает на любом ПК |
| `theme` | Зарезервировано (`terminal`) |
| `video_format`, `audio_format` | Форматы по умолчанию (`mp4`, `mp3`) |

Если указать в `download_path` абсолютный путь, он будет работать только на вашем ПК. При выборе папки через кнопку `[...]` приложение сохраняет туда абсолютный путь — не коммитьте локальные изменения `config.json`.

### FFmpeg

Приложение ищет `ffmpeg.exe` в следующих местах:

1. `ffmpeg/bin/ffmpeg.exe` рядом со скриптом или exe;
2. `ffmpeg.exe` рядом со скриптом или exe;
3. в системном `PATH`.

Без FFmpeg можно скачать один поток (обычно до 720p/1080p в зависимости от видео), но объединение видео+аудио и извлечение MP3 работать не будут.

### Сборка EXE

```powershell
python -m pip install pyinstaller
python -m PyInstaller --clean --noconfirm Downloader.spec
```

Готовый файл появится в `dist/Downloader.exe`. Если папка `ffmpeg/bin/` с `ffmpeg.exe` и `ffprobe.exe` существует на момент сборки, она будет включена в сборку.

### Структура проекта

| Файл | Назначение |
|---|---|
| `downloader.py` | Основное приложение: интерфейс Tkinter, загрузка через `yt-dlp`, работа с FFmpeg |
| `url_utils.py` | Проверка и нормализация ссылок YouTube |
| `config.json` | Пользовательские настройки (портативные значения по умолчанию) |
| `requirements.txt` | Зависимости Python |
| `RD.vbs` | Скрытый запуск приложения на Windows |
| `Downloader.spec` | Конфигурация сборки PyInstaller |
| `.github/workflows/ci.yml` | Workflow GitHub Actions |
| `.gitignore` | Исключения Git |

### Безопасность и публикация

- Не добавляйте в репозиторий личные API-ключи, токены и пароли.
- Не коммитьте `config.json` с абсолютными путями вида `C:\Users\<имя>\...` и заполненным `youtube_api_key`.
- Перед коммитом проверяйте `git diff`, особенно если запускали приложение и меняли настройки.
- Не публикуйте папку `__pycache__` и другие локальные артефакты.

### Правовое примечание

Используйте приложение только для материалов, которые вы вправе сохранять. Соблюдайте условия использования YouTube, авторские права и применимое законодательство.

---

## English

### About

YouTube Downloader is a terminal-style desktop application built with Python and Tkinter for retrieving YouTube video information and saving video or audio. It validates the URL, fetches metadata with `yt-dlp`, lists available qualities, and downloads the selected format. FFmpeg is used to merge video and audio and to extract MP3.

### Features

- strict YouTube URL validation (`youtube.com`, `youtu.be`, `m.youtube.com`, `music.youtube.com`, Shorts, embed, live);
- video title, channel, duration, and available quality detection;
- quality selection from 144P up to 4K, plus `BEST_QUALITY` and `AUDIO_ONLY_MP3`;
- destination folder selection;
- progress and speed display with cancellation;
- settings window for the YouTube API key and default quality;
- settings stored in `config.json` next to the script or executable;
- hidden Windows launcher via `RD.vbs`;
- standalone EXE build with PyInstaller (`Downloader.spec`).

### Requirements

- Windows 10/11 to launch through `RD.vbs` (`downloader.py` itself runs on any OS with Python and Tkinter);
- Python 3.10+ with Tkinter (included by default in the python.org installer);
- for `RD.vbs`: `pythonw.exe` must be available in `PATH`;
- FFmpeg is optional for basic single-stream downloads, but required to merge video and audio at maximum quality and for `AUDIO_ONLY_MP3`.

### Installation and launch

```powershell
git clone <repository-url>
cd <repository-folder>
python -m pip install -r requirements.txt
python downloader.py
```

Alternatively, after installing dependencies, double-click `RD.vbs` to start the app without a console window.

Notes for `RD.vbs`:

- dependencies must be installed in the same Python whose `pythonw.exe` is in `PATH` (`python -m pip install -r requirements.txt` works when `python` and `pythonw` come from the same installation);
- if dependencies were installed into a virtual environment, `RD.vbs` will not activate it — run `python downloader.py` from the activated environment instead;
- if `pythonw.exe` is missing, `RD.vbs` shows an error dialog; errors inside the app itself are still invisible because it runs without a console;
- the project folder must be writable: the app creates `downloads/` and saves `config.json` next to itself.

### Usage

1. Paste a YouTube video URL into `URL_INPUT`.
2. Click `[ GET_INFO ]` to fetch the title, channel, duration, and available qualities.
3. Choose a quality and, optionally, a destination folder.
4. Click `[ START_DL ]` to start downloading; `[ ABORT ]` cancels the current download.
5. `[SETTINGS]` opens the API key and default quality settings.

### Configuration

Settings are stored in `config.json` in the project root (or next to the executable):

| Key | Purpose |
|---|---|
| `youtube_api_key` | YouTube API key; empty by default. Stored in plain text — never commit it |
| `default_quality` | Default quality, e.g. `BEST_QUALITY` or `1080P` |
| `download_path` | Download folder. Defaults to `downloads`, a relative path resolved against the script/executable folder, so it works on any PC |
| `theme` | Reserved (`terminal`) |
| `video_format`, `audio_format` | Default formats (`mp4`, `mp3`) |

An absolute path in `download_path` only works on your own machine. Choosing a folder with `[...]` saves an absolute path into `config.json` — do not commit local changes to that file.

### FFmpeg

The app looks for `ffmpeg.exe` in:

1. `ffmpeg/bin/ffmpeg.exe` next to the script or executable;
2. `ffmpeg.exe` next to the script or executable;
3. the system `PATH`.

Without FFmpeg, single-stream downloads still work (usually up to 720p/1080p depending on the video), but merging video+audio and MP3 extraction will not.

### Building the EXE

```powershell
python -m pip install pyinstaller
python -m PyInstaller --clean --noconfirm Downloader.spec
```

The output is `dist/Downloader.exe`. If an `ffmpeg/bin/` folder containing `ffmpeg.exe` and `ffprobe.exe` exists at build time, it is bundled into the build.

### Project structure

| File | Purpose |
|---|---|
| `downloader.py` | Main app: Tkinter UI, `yt-dlp` downloads, FFmpeg handling |
| `url_utils.py` | YouTube URL validation and normalization |
| `config.json` | User settings (portable defaults) |
| `requirements.txt` | Python dependencies |
| `RD.vbs` | Hidden Windows launcher |
| `Downloader.spec` | PyInstaller build configuration |
| `.github/workflows/ci.yml` | GitHub Actions workflow |
| `.gitignore` | Git ignore rules |

### Security and publishing

- Never add personal API keys, tokens, or passwords to the repository.
- Do not commit `config.json` containing absolute paths like `C:\Users\<name>\...` or a filled-in `youtube_api_key`.
- Check `git diff` before committing, especially after running the app and changing settings.
- Do not publish `__pycache__` or other local artifacts.

### Legal note

Only use the application to save content you are authorized to download. Follow YouTube's Terms of Service, copyright rules, and applicable laws.
