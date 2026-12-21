# imurd AI 2.7 (beta)

> **This is a beta.** Review the edits before you apply them. Local checks run code the agent wrote. On Windows and Linux they run isolated, without network and without access to your files; Node.js checks on Windows, all checks on macOS and the preview still run with your user rights and network access. Do not trust a result nobody reviewed, above all for servers and security.

[Русская версия](README.ru.md)

A terminal manager for running a local LLM with [llama.cpp](https://github.com/ggml-org/llama.cpp) and for letting the [OpenCode](https://opencode.ai) agent work on a **copy** of your project. The model runs on your machine and needs no cloud API keys. The manager goes online only for downloads and update checks you start: GitHub releases of llama.cpp and Hugging Face.

The user interface is in Russian.

## What it does

- **Picks a build for your hardware.** Detects the GPU, VRAM, RAM and CPU cores, then installs the matching llama.cpp build: CUDA 13 or CUDA 12 for NVIDIA, Vulkan for AMD and Intel, CPU-only otherwise. Integrated graphics is kept out of the way when a discrete GPU is present.
- **Suggests a model that fits.** A catalog of single-file GGUF models from [ggml-org](https://huggingface.co/ggml-org), rated for your machine: fits, fits but slow, does not fit. It downloads the model with a SHA-256 check and creates a launch profile: context size from free memory, threads by physical cores, quantized KV cache when memory is tight.
- **Runs coding tasks safely.** Each task runs in a fresh copy of your project with a Git baseline. The agent's tools cannot edit your files, use the network or run arbitrary commands. Only the test command you allowed is permitted. Tests run on this computer do execute code the agent wrote, with your rights and network access. You review the diff, apply it to your project with one button and can undo that with another.
- **Shares models with LM Studio and Ollama.** Models they already downloaded appear in the list and run in place; ours can be shown in LM Studio through a hard link. No copies, no second download, no network.
- **Project facts.** Before each job the program itself, without the model, collects a short note about the project: stack, check commands, protected paths from `AGENTS.md`, a map of files with their functions and classes, at most ~800 tokens. The agent gets your task word for word with the note below it. Measured: on 5 tasks, 3 runs each, 13 of 15 solved with the facts against 10 of 15 without, with 18 % fewer tokens per solved task (`bench/brief_ab.py --variants AC`). On by default; `"facts": false` in `settings.json` turns it off.
- **Task wizard and templates.** AGENTS.md from the project, clarifying questions, a structured task; ready templates for common jobs. Measured against it: on 5 tasks with hidden tests, 3 runs each, isolated OpenCode and Qwen3.8-35B solved 11 of 15 with the plain task and 3 of 15 with the composed one, taking three times longer. Use it to get to know a project; give the agent a short task in your own words (`bench/brief_ab.py`). A job can continue from the previous run, or run step by step: the model splits the task into 2–6 steps that run one after another in the same copy, each with its own attempts and checks; a failed step stops the rest. Measured against it: on 3 multi-file tasks, 2 runs each, one run solved 4 of 6 and step mode 2 of 6, taking 2–4 times longer (`bench/modes_ab.py`), so it is off by default.
- **Convenience.** Windows notification when a job ends, edits open in VS Code, desktop shortcuts, a browser chat without the terminal (`chat.bat`).
- **Chat**, benchmarks, profile tuning, model and build updates with rollback.

## Requirements

- Windows 10/11 x64. Linux works from source through `start.sh`; macOS is covered by CI only, nobody has tried it on a real Mac
- Python is not needed for the portable archive. From source: Python 3.12 in `PATH`
- For coding tasks: [Git](https://git-scm.com) and the OpenCode CLI 2.x (tested with 2.0.15). When they are missing, the button **Установить Git и OpenCode** downloads official archives of pinned versions (the same OpenCode file the program was measured with, a baseline build for processors without AVX2), checks their SHA-256 and unpacks them into the program's `companions` folder. The system is not changed, and your own copies in `PATH` come first. On Linux and macOS it installs only OpenCode
- Optional: Docker Desktop with Linux containers, to run tests of Python projects without third-party packages in an isolated container

## Quick start

1. Download `imurd-ai-<version>-win64.zip` from [Releases](https://github.com/imurd/imurd-ai/releases) and unpack it. It contains an embedded Python and all dependencies. Or clone the repository: then `start.bat` creates `.venv` on first launch.
2. Run `imurd.exe` (in a clone: `start.bat`). It is a small launcher that starts the embedded Python in its console; `imurd.exe --version` prints the version. The archive is not signed yet, so Windows may say "Windows protected your PC": click **More info** → **Run anyway**. To make sure the archive was not replaced, compare its SHA-256 (`certutil -hashfile imurd-ai-<version>-win64.zip SHA256`) with the `.sha256` file of the release. On first launch it creates `settings.json` from `settings.example.json`.
   Once a day the program asks GitHub for the list of releases (no data about your computer is sent) and names a newer version on the **Обновления** tab. `"check_app_updates": false` in `settings.json` turns it off. A new version goes into a new folder: copy `settings.json` and, if you need them, `models` and `jobs` over.
3. Open the **Модель** tab → **Подбор под этот компьютер** and press **Скачать и настроить**. This installs llama.cpp, downloads the recommended model and creates a profile.
4. Ask something in the **Чат** tab, or open the **Задача** tab, choose your project folder, describe the task and run it.

Keys: `F5` launch settings · `F6` rescan models and builds · `F8` cancel · `Ctrl+Q` quit and stop the server.

## Which model for which machine

The wizard decides on the spot from detected memory. Typical results:

| Machine | Build | Recommended model | Context |
|---|---|---|---|
| 4 GB RAM | CPU | Qwen3.5-0.8B Q8_0 | 4K |
| 8 GB RAM, integrated graphics | CPU | Qwen3.5-0.8B Q8_0 (short answers only, too weak for coding tasks) | 24K, q8_0 KV |
| 12 GB RAM, no GPU | CPU | Qwen3.5-4B Q4_K_M | 24K, q8_0 KV |
| 16 GB RAM, no GPU | CPU | Qwen3.5-4B Q4_K_M | 32K, q8_0 KV |
| 16 GB RAM + 6 GB NVIDIA | CUDA 12 | gemma-4-26B-A4B Q4_0 (MoE) | 24K, q8_0 KV |
| 32 GB RAM + 8 GB GPU | CUDA / Vulkan | Qwen3.6-35B-A3B Q4_K_M (MoE) | 32K |

Mixture-of-experts models read only a few billion parameters per token, so they stay usable with most weights in system RAM.

**Другие модели…** inside the wizard searches GGUF repositories on Hugging Face, by default only from authors who publish working conversions (ggml-org, unsloth, bartowski, lmstudio-community, Qwen, google, mistralai, microsoft). A repository shows its single-file GGUF quantizations with the same ✓ + ~ × marks, and the chosen file gets a short card: size, what it is good for, the memory it needs, the quantization, the license. Files that do not fit, gated repositories and multi-part files are not downloaded; a warning appears when the installed llama.cpp build does not name the model's architecture. The download is checked against the SHA-256 Hugging Face publishes. **Добавить файл** registers your own `.gguf` by path: it stays where it is, and removing it from the list never deletes it.

## Measured performance

RTX 4070 Laptop (8 GB), 32 GB RAM, llama.cpp b13435. Medians of 2–3 runs.

| Model | Build / profile | Prompt, tok/s | Generation, tok/s |
|---|---|---|---|
| gemma-3-1b Q4_K_M | CUDA | 15 483 (2K) | 197 |
| gemma-3-1b Q4_K_M | Vulkan | 13 649 (2K) | 181 |
| gemma-3-1b Q4_K_M | CPU, 24 cores | 427 (2K) | 63 |
| Qwen3.8-35B-A3B Q4_K_M | CUDA, 32K f16 KV | 484 (8K) | 45.5 |
| Qwen3.8-35B-A3B Q4_K_M | CUDA, 64K q8_0 KV | 390 (8K) | 44.2 |

Vulkan reached about 92 % of CUDA speed here, which makes it a good path for AMD and Intel GPUs. AMD and Intel hardware has not been tested yet.

## How a coding task is isolated

- The project is copied to `jobs\<timestamp>\project`. `.git`, virtual environments, `node_modules`, `.env*`, keys, databases and model weights are skipped. Work only with trusted projects: the filter does not guarantee that every secret is removed.
- OpenCode runs with `--standalone` and a generated `opencode.json` kept outside the copy. It gets an empty home of its own, so your global OpenCode config, `AGENTS.md`, plugins and skills from `~/.config/opencode`, `~/.claude` and `~/.agents` do not reach the job; only the project's own `AGENTS.md` does. The config allows only the local model, no web access, no subagents, edits only inside the copy. Shell commands are denied. The exception is a fixed set of test commands (`python -m unittest`, `python -m pytest -q` and a few variants, no other arguments), and only if you allowed local tests for this task. Compound commands are denied too. `.claude` and `.agents` folders of the project are not copied. The agent may not write `AGENTS.md`, OpenCode config files (`opencode.json(c)`, `.opencode/`) or skill folders (`.claude/`, `.agents/`); a job that does is stopped, and such files never reach the patch.
- Tests run either in Docker (`--network none`, read-only, limited CPU, memory and processes) or locally after explicit consent. Local tests and checks execute code and tests written by the agent, so they run isolated where the system allows it, with no administrator rights needed:
  - **Windows:** an AppContainer (`imurd.checks`). No network, localhost included; it may change only the job copy and a temporary home of its own; your folders stay closed. The program grants and later takes back access to the copy and the tools the check needs. Node.js checks run outside it: Node in an AppContainer hangs when it starts a child process, which test runners and bundlers do. A tool folder the container may not read (the Node.js installer closes its own) is copied once to `companions\mirrors`.
  - **Linux:** `unshare` with its own network and mount namespaces: no network, `/home`, `/root`, `/mnt` and `/media` are empty except the job folder and the tools of the check.
  - **macOS:** not isolated yet.
  - The outcome of each job says whether its checks ran isolated. `"isolation": false` in `settings.json` turns it off. The preview always runs outside: a container cannot open the local server to the browser.
  Without isolation local tests run with your user rights and network access: use them with projects you can review. Docker runs `python:3.12-slim` without network, so it suits only Python projects without third-party packages; others are refused before the agent starts. A failing run is retried up to three times with the test output; a project without tests is reported as unchecked.
- **Project checks** (local, same consent) run the commands listed in backticks under `## Проверка` in `AGENTS.md`, or, without that section, the ones found in the project: `lint`, `typecheck`, `test` and `build` scripts of `package.json`, `ruff check .`, pytest or unittest, `cargo test`, `go test ./...`. They run in order until the first failure, and the output goes back to the agent. npm checks need the packages installed in the source project: the program copies its `node_modules` once per job, puts the copy in place only while it runs the checks and deletes it at the end, so the agent's code cannot damage your project's packages; the agent itself never runs npm. The task wizard writes the found commands into the `Проверка` section. When the project has a web page (see **Предпросмотр**) and Edge, Chrome or Chromium is installed, the program opens it headless after the checks; errors in the page console (`Uncaught…`, `Error`, `Failed to load` and the like) go back to the agent like failing tests.
- Each job records its time, attempts, prompt and generated tokens, test outcome and patch size in `jobs\<run>\status.json`.
- **Предпросмотр** shows a web project before you apply it. A `dev`, `start` or `preview` script of `package.json` is started (packages come from a temporary copy of the source's `node_modules`); otherwise `index.html` from the root, `public`, `dist`, `build`, `docs` or `site` is served. Headless Edge, Chrome or Chromium with an empty profile takes screenshots at 1280 and 390 pixels, the page's console messages are collected, and the server is stopped. The images are in `jobs\<run>\preview`. Starting a dev server runs project code, so use it with projects you trust.
- **Перенести в проект…** applies `changes.patch` to your folder only after `git apply --check` succeeds and you confirm. A patch that touches protected paths from the `Нельзя` section or `AGENTS.md` is refused, also for failed and interactive jobs. The confirmation warns when the job failed or its tests did not pass.
- **Отменить перенос…** takes the applied patch back out, also after the copy is gone. If those files changed since, it refuses and changes nothing.

## What to expect from a local model

The program shows this hint (in Russian) for the chosen model in the setup wizard and on the **Задача** tab:

| Model | RAM without a GPU | Good for | Not for |
|---|---|---|---|
| 0.8B, E2B | 4–8 GB | checking that everything starts, short questions | coding tasks |
| 4B, E4B | 12–16 GB | chat, explaining code, an edit in one file | new apps, edits across files; it may invent facts |
| 12B | 8 GB GPU | edits in one or two files, tests from a description | large refactoring |
| 20B, 26B, 35B | 24 GB and more | small edits, tests, simple pages and programs | large refactoring, servers and security without human review |

This is a guide by model size. Measurements exist only for Qwen3.8-35B (21 of 30 small tasks solved) and, few, for Qwen3.5-4B.

A 35B MoE model at 4-bit is useful for scaffolding, tests from a specification, small focused edits and documentation. Multi-file refactoring and long agentic sessions are much less reliable than with frontier cloud models. The context window is also much smaller in practice: OpenCode alone uses about 8.5K tokens of a 32K window. Use a 64K profile (`Coding 64K`) for larger tasks and keep each task small and explicit. Jobs need a window of at least 24K with OpenCode (its own prompt and tools take about 9K, and in a 16K window it compacts at once, which a small model fails at) and 12K with the experimental pi harness; they refuse to start with less. The profile for weak PCs uses 24K with a q8_0 KV cache when memory allows.

## Development

```
run-checks.bat
```

It runs all self-checks (`check*.py`). They use mock servers and do not need a GPU. The same checks run in GitHub Actions on Windows, Linux and macOS; the agent itself is replaced by a stub there.

| File | Purpose |
|---|---|
| `manager.py` | Textual application, tabs and actions |
| `core.py` | settings, llama-server process, API helpers |
| `hardware.py` | hardware detection, build choice, model catalog, profiles |
| `firstrun.py` | first-run setup |
| `updates.py`, `replace.py` | download and verified replacement of models and builds |
| `work.py` | project copies, OpenCode runs, tests, patch apply |
| `lab.py`, `experiments.py` | benchmarks and reports |

## License

[MIT](LICENSE). llama.cpp, OpenCode, Textual and the models have their own licenses. Check each model's license on its Hugging Face page before use. This project is not affiliated with llama.cpp, OpenCode or the model authors.
