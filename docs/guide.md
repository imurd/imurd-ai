# Iskin: the full guide

The command, the archives and the folders keep the technical name `imurd`.

[Short overview](../README.md) · [Русская версия](guide.ru.md)

## What you need

- Windows 10/11 x64 or Linux x86-64 (glibc 2.17 or newer). macOS is not supported at this stage. AMD and Intel graphics are untested.
- No Python to install: the release archive has its own. A copy of the repository starts with `start.bat` or `start.sh`, which make a `.venv` (Python 3.12 needed).
- Git and OpenCode CLI 2.x (tested on 2.0.15). When they are missing, the program downloads pinned versions, checks their SHA-256 and keeps them in its own `companions` folder. The system is not changed; your own Git and OpenCode from `PATH` come first.

## Quick start

1. Download `imurd-ai-<version>-win64.zip` from [Releases](https://github.com/imurd/imurd-ai/releases) and extract it (**Extract all…**). On Linux: `tar xzf imurd-ai-<version>-linux-x64.tar.gz` and `./start.sh`.
2. Run `imurd.exe`. The archive is not signed yet: if Windows shows "Windows protected your PC", click **More info** → **Run anyway**. To check the archive: `certutil -hashfile imurd-ai-<version>-win64.zip SHA256` against the `.sha256` file of the release.
3. The first time, the program installs the llama.cpp build for your hardware and shows the models for this computer. Pick one with the arrows and press Enter: it downloads with a SHA-256 check.
4. The program offers the `imurd` command once. After a yes, go to a project folder in any terminal and type `imurd`, as with `claude` or `codex`.
5. Then the program offers once to show how it works: in the demo project `Documents\imurd AI projects\demo` a test fails, the agent fixes the code in a copy of the project, the program checks its work with tests and asks whether to bring the edits over. It takes about 2 minutes; the `t` key works the same way.

## The start screen

At the top: the computer (graphics, memory), the project folder when Iskin was started in one, "● server running" and how full the context is. Below, the models.

| Key | What it does |
|---|---|
| ↑ ↓ | choose a model |
| Enter | work on the project in OpenCode |
| `c` | chat in the browser |
| `r` | research a question on the web |
| `t` | a checked task: the agent works alone, the program checks |
| `f` | photo without the background |
| `s` | server settings |
| `d` | delete a model from the disk |
| `u` | update the llama.cpp build |
| `q` | quit and stop the server |

The language follows the system. To change it: `"language": "en"` or `"ru"` in `settings.json`.

## Models

The list holds up to 10 models that suit this computer, the most useful first; downloaded ones are above the rest.
- ★ — the best for this computer;
- "chosen", "ready" — already on the disk;
- "↓ N GB" — downloads when chosen;
- "outdated: you have …" — you already have a newer model of the same family and about the same size: delete the old one with `d`;
- "knowledge …" — up to when the model knows the world. It knows nothing later unless it searches the web (`r` or the "agent searches and reads the web" option).

The list comes from the GGUF models of ggml-org (the llama.cpp team's own conversions) and is refreshed daily. One exception: the Qwen4-35B-A3B GSQ-RCO Q3_K quant by [ISTA-DASLab](https://huggingface.co/ISTA-DASLab). On 30 small agent tasks it solved 28 with MTP, about two minutes a task on an RTX 4070 Laptop (8 GB, 32 GB RAM); ggml-org's Qwen4 Q4_K_M solved 28 too, but at six minutes a task. Its n-gram table (20 GiB) is read from the disk, so it needs an SSD.

`d` deletes a model from the disk after a confirmation. The model of the running server cannot be deleted.

**The llama.cpp build** follows the hardware: NVIDIA with a CUDA 13 or 12.4+ driver gets CUDA, older NVIDIA, AMD or Intel get Vulkan, no graphics card gets the CPU build. With both discrete and integrated graphics, the model stays on the discrete one.

**A newer llama.cpp build.** Once a day the program looks at the list of llama.cpp releases on GitHub (nothing about the computer is sent). When a newer build is out, a line "A newer llama.cpp build … is out · update — u" shows under the models. After `u` and a yes, the build is downloaded beside the old one and the model is started on it. If it fails to start, the old build stays in use. The old one is removed only after a separate yes; a build named in settings.json as `server` is never offered for removal. `u` without that line checks the releases at once.

## Settings (`s`)

Space turns an option on or off, ← → change the context window, Enter or `q` is done. When something changed, the server restarts.

| Setting | What it gives (measured on an RTX 4070 Laptop) |
|---|---|
| MoE: experts in RAM, the rest in video memory | a large MoE model runs with 8 GB of video memory |
| MTP: the model guesses the next tokens | 11–13 % faster, same quality; ISTA Q3_K: 28 of 30 tasks against 26 without MTP |
| n-gram: repeats of text already written | a file with a small edit comes 2–6 times faster |
| compressed q8_0 cache | twice the context window in the same memory |
| prompt cache on the disk | the same conversation restarts in 0.2 s instead of 15 s on Qwen4 |
| the agent searches and reads the web | fresh data; off by default |
| context window | how much text the model keeps in mind; OpenCode itself takes about 8.5K |

The MTP row is missing when the chosen model has no MTP layer.

## Working on a project (Enter)

1. The folder: the one Iskin was started in, else the program asks for a path. A name without a path is a new project in the program's projects folder. A missing folder is made after a yes.
2. If the project had conversations already, the program lists them: "+ New conversation" and the earlier ones, with their title and date. An earlier conversation opens in its own copy, with that copy's edits; if the copy was removed by the cleanup, a new conversation starts.
3. OpenCode opens in a **copy** of the project, in this terminal. Write what to do. Ctrl+C leaves. Do not switch conversations inside OpenCode (`/sessions`): the edits would go to the copy of the other conversation. Leave and pick the conversation in Iskin's list.
4. The program lists the edits and asks whether to bring them into your folder. Without a yes your folder stays as it was, and the copy stays in `jobs\<date-time>\<project name>`. Edits brought over once are not brought again: going on with a conversation gives only the new ones.

Conversations are kept in the program's folder, in `history\<project name>-…`, one folder a project. Your own OpenCode does not see them, nor they it.

**What OpenCode may do:** edit the files of the copy without a question: it is a copy, and the edits reach your folder only after a yes. It asks before running a command: commands run with your rights and are not isolated. Only exact read-only commands pass without a question: `git status`, `git diff`, `git log`, `ls` and the like. The model runs the project's checks itself with the command `imurd-check`, also without a question: imurd runs them in a sandbox, without network and without access to your personal files. The list of checks comes from your folder (the "Checks" section of `AGENTS.md`, or the pytest, unittest, ruff and other checks found there), and the model cannot change it. Where the sandbox is not available, `imurd-check` runs nothing. On Windows, Node.js checks run in the sandbox with Node 22.8 or later when they run node itself: `node --test`, or `npm test` whose script is one node command. Jest, Vite and other test runners do not work in the sandbox on Windows and are skipped. Other commands it writes itself, such as `python -c "…"`, a script of the project or `node`, it runs with the command `imurd-run`, also without a question: it lists them in `.imurd-run`, and imurd runs them in the same sandbox, up to 5 at a time and 2 minutes each. The model deletes files with the command `imurd-rm`, also without a question: it deletes only files inside the copy listed in `.imurd-delete`, never `.git`, `AGENTS.md` or protected files; the deletions show among the edits before they are brought over. A checked task (`t`) works the same way, with the reading commands, `imurd-check`, `imurd-run` and `imurd-rm`. Other test and build commands ask, since they run code the model wrote without isolation. Only local models: other providers are denied. Your OpenCode settings, plugins and skills from `~/.config/opencode`, `~/.claude` and `~/.agents` stay out. The agent may not change `AGENTS.md`, the OpenCode settings or skill folders.

**Not copied:** `.git`, virtual environments, `node_modules`, caches, `.ssh`, `.aws`, `.env*`, keys, databases, logs, archives, executables, model weights, and at the project's root also `build`, `dist`, `target`, `logs`. The filter cannot promise that no secret gets into the copy: work with projects you trust.

**The web.** With "the agent searches and reads the web" on, OpenCode searches with the Exa search built into it (no key needed) and reads pages, asking before each request. The requests go to Exa and to the sites: say no when a request holds code or data of the project. With the option off, the agent has no web access.

## How full the context is

When the window fills up, a local model starts to lose the thread: the server cuts the start of the conversation or refuses a request. The program reads this from the server's log and shows it on the start screen: "context 27K of 32K · 85 %".
- below 60 %: dim;
- from 60 %: yellow;
- from 80 % or after a cut: red, with advice: a new session (`/new` in OpenCode) or a larger window in the settings.

The same advice appears right after leaving OpenCode. The output of one tool of the agent is capped at a quarter of the window: a long page or file is read in parts instead of filling the window.

## Research (`r`)

A question → a search → `research.md` in the project.
1. The model writes two web search queries in English.
2. Exa finds pages and gives their text.
3. The model reads each page in its own request with a fresh window and notes the facts with their dates.
4. A last request turns the notes into a report: a short answer, details with source numbers, what the sources do not say, the links.

The report is shown on screen and, after a yes, saved into the project folder as `research.md`, or as `research-2.md` and so on when one is there. Then you can ask OpenCode: "read research.md and …". On Qwen4 35B A3B four pages take about a minute.

The question and the page addresses go to Exa. When the web option is off, the program asks before the first research. The model sometimes slips in a word of another language; check the facts against the links.

**Exa key.** Without a key Exa limits the number of requests: when the limit runs out, the program asks to wait a few minutes. Your own free key (no card) lifts the limit: create it at dashboard.exa.ai/api-keys and put it in `settings.json`: `"exa_key": "…"`. Research, OpenCode's search and the browser chat use it. Iskin's chat takes it at each opening (llama.cpp's chat on its first visit only, later the key goes in its settings, MCP).

## Chat in the browser (`c`)

Opens Iskin's chat in the browser. On the left, the conversations by day with a search; on the right, the answer: Markdown, code with highlighting and a Copy button, the model's thinking folded. Your own message can be edited and sent again, the last answer retried, an answer stopped with ■. Enter sends, Shift+Enter starts a new line. The theme follows the system, or is light or dark (bottom left).

Conversations are kept only in this browser, on this computer. Models are switched in the list below the input field: a new model loads in 4–20 seconds, memory holds one. The chat works without the internet: everything the page needs is in the program's folder `webchat`.

**Photos.** Models marked "reads photos" in the list describe pictures: what is in a photo, the text on it, the error on a screenshot. Attach a picture with the plus, paste it or drop it on the input field: the chat switches to the model's "(photo)" entry by itself. The plain entry takes no pictures, but OpenCode is faster on it: the picture file (mmproj) takes video memory, and on 8 GB text is about 20 % slower with it. When a downloaded model lacks this file, opening the chat offers to download it (0.5–1 GB). The ISTA Qwen4 gets the file of the same model from ggml-org.

**Web search.** The "🌐 Web" button under the input field. When it is on, the model decides itself whether to search: fresh news, prices, program versions it searches with Exa and reads the pages it needs (up to five searches and readings per answer), what it knows well it answers at once. What it searched and which pages it found shows in the folded "Web" line above the answer, the sources as links. The queries and page addresses go from the browser straight to Exa: keep search off for conversations with personal data. The button starts as the "agent searches and reads the web" option, then the browser remembers your choice. Small models search worse: if the model does not search, ask it plainly "search the web for…".

**The panel on the right**, as Claude's artifacts. When the model writes a page, a game, an SVG picture or a Markdown document, the answer shows a card in place of the code, and the panel opens on the right: the page runs right in it. The "Code" tab shows the text, ⧉ copies, ⤓ downloads the file (`.html`, `.svg`, `.md`). Long code (40 lines and more) stays in the answer with an "Open in the panel" button. The ‹ › arrows go through all such results of the conversation, a card opens its own. The page in the panel is shut off from the chat: it does not see your conversations. The model is told to keep everything inside one file, without links to other sites, so the page works without the internet too.

**Workspaces.** On the left, "Workspaces" → "＋", give a name (say, "Petitions law") and add documents: "＋ Files", "＋ Folder", or drop them on the page. PDFs with text (scans need recognition first), Word (`.docx`), TXT, Markdown and HTML are read. Documents are cut into pieces by paragraphs and articles, and the small search model Qwen3-Embedding 0.6B (0.6 GB, Apache-2.0) computes the "meaning" of each. It runs on the processor in its own server on the chat's port + 1, the video card stays with the main model. On the first opening of the chat Iskin offers to download it.

A conversation started on the workspace's page answers from its documents: the 6 pieces closest to the question (and the one before it) are found, and the model gets them with the instruction to answer only from them, or to say that they hold no answer. The numbers [1], [2] in the answer are links: the piece opens in the panel on the right, and all pieces found show in the "Documents" line above the answer. Such conversations are marked 📁 in the list. A changed file added again replaces its older version. The text of the documents and the index are kept only in this browser; the files on the disk are not changed. The model can be wrong: check the answer against the piece, laws above all.

llama.cpp's former chat comes back with `"webchat": "llama"` in `settings.json`.

## A checked task (`t`)

The agent works alone, without questions, and the program checks the result.
1. Give the project folder (Enter: a new project from the ready starters) and the task in one line.
2. The agent edits a copy. After each attempt the program runs the project's checks and gives the agent their output, up to three attempts. Ctrl+C stops it.
3. As with a project, the edits reach your folder only after a yes.

**The project's checks:** the commands of the `## Проверка` (Checks) section of `AGENTS.md`, each in backticks; without it, the ones found from the files: the `lint`, `typecheck`, `test`, `build` scripts of `package.json`, `ruff check .`, pytest or unittest, `cargo test`, `go test ./...`. The program opens an `index.html` page in a headless browser itself: console errors go to the agent.

**Isolated checks** (they run code the agent wrote):
- **Windows:** an AppContainer without network, localhost included; only the copy and the check tools are reachable. Node.js checks run outside the container.
- **Linux:** `unshare` without network, home folders empty.
- To turn it off: `"isolation": false` in `settings.json`.

## Photos without the background (`f`)

Paste the path of a photo or a folder of photos (JPG, PNG, WebP, BMP, TIFF). The program asks where to save: Enter for a folder "no background" beside the photos, or paste a path of your own. There each photo gets a PNG with a transparent background: `name-no-bg.png`. The photos do not change, and existing files are never replaced. Everything runs on this computer; the photos go nowhere.

The model is picked with the arrows, Enter to choose. The models of [rembg](https://github.com/danielgatis/rembg), with its processing:
- **RMBG 2.0** by BRIA (976 MB), rembg's default. Licence CC BY-NC 4.0: **non-commercial use only**. Work for clients, a shop or advertising needs a licence from BRIA. First in the list.
- **BiRefNet lite** (214 MB), MIT licence: for commercial photos and weak PCs.

A model is downloaded once, after a yes. It removes the background; it does not redraw or enhance the photo.

After the model comes the background, with the arrows too:
- **transparent**: a PNG, as above;
- **white**, **a colour of your own** (`#F2F2F2`, `240,240,240` or a name such as `lightgray`), **the photo's own background, blurred** or **another picture** (it fills the frame, cut to its proportions): a JPG `name-new-bg.jpg` in a folder "new background".

The new background is put in without AI: the person or the object stays as in the photo, nothing is drawn.

Photos without their background already (a PNG with transparency, from the folder "no background" for example) go straight onto the new background: no model is needed or downloaded, a fraction of a second per photo. For them the list has no "transparent" and no "blurred" background: their own background is gone.

## Files

- `settings.json` — the settings; made from `settings.example.json`.
- `models\` — models, `versions\` — llama.cpp builds, `companions\` — the program's Git and OpenCode.
- `jobs\<date-time>\` — project copies, the edits (`changes.patch`) and logs.
- `logs\` — server logs.
- `diagnostics.bat` — checks the environment.

## What to expect from a local model

| Model | Memory | Good for | Not for |
|---|---|---|---|
| 0.8B, E2B | 4–8 GB | checking that everything runs, short questions | coding tasks |
| 4B, E4B | 12–16 GB | chat, explaining code, an edit in one file | new apps, edits across files; may make facts up |
| 12B | an 8 GB graphics card | edits in one or two files, tests from a description | large rewrites |
| 20B–35B | from 24 GB | small edits, tests, simple pages and programs | large rewrites, servers and security without a human review |

A 35B MoE model handles starters, tests from a description, targeted edits and documentation well. Refactoring across many files and long sessions are much less reliable than with cloud models: the window is smaller and the model weaker. Give small, clear tasks and start a new session when the context counter turns red.
