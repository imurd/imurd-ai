# imurd AI: the full guide

[Short overview](../README.md) · [Русская версия](guide.ru.md)

## What it does

- **Picks a build for your hardware.** Detects the GPU, VRAM, RAM and CPU cores, then installs the matching llama.cpp build: CUDA 13 or CUDA 12 for NVIDIA, Vulkan for AMD and Intel, CPU-only otherwise. Integrated graphics is kept out of the way when a discrete GPU is present.
- **Suggests a model that fits.** A catalog of GGUF models, mostly from [ggml-org](https://huggingface.co/ggml-org), rated for your machine: fits, fits but slow, does not fit. It downloads the model with a SHA-256 check and creates a launch profile: context size from free memory, threads by physical cores, quantized KV cache when memory is tight.
- **Runs coding tasks safely.** Each task runs in a fresh copy of your project with a Git baseline. The agent's tools cannot edit your files, use the network or run arbitrary commands. Only the test command you allowed is permitted. Tests run on this computer do execute code the agent wrote, with your rights and network access. You review the diff, apply it to your project with one button and can undo that with another.
- **Shares models with LM Studio and Ollama.** Models they already downloaded appear in the list and run in place; ours can be shown in LM Studio through a hard link. No copies, no second download, no network.
- **Project facts.** Before each job the program itself, without the model, collects a short note about the project: stack, check commands, protected paths from `AGENTS.md`, a map of files with their functions and classes, at most ~800 tokens. The agent gets your task word for word with the note below it. Measured: on 5 tasks, 3 runs each, 13 of 15 solved with the facts against 10 of 15 without, with 18 % fewer tokens per solved task (`bench/brief_ab.py --variants AC`). On by default; `"facts": false` in `settings.json` turns it off.
- **Task wizard and templates.** AGENTS.md from the project, clarifying questions, a structured task; ready templates for common jobs. Measured against it: on 5 tasks with hidden tests, 3 runs each, isolated OpenCode and Qwen3.8-35B-A3B (an unofficial distill by Empero, not a Qwen release) solved 11 of 15 with the plain task and 3 of 15 with the composed one, taking three times longer. Use it to get to know a project; give the agent a short task in your own words (`bench/brief_ab.py`). A job can continue from the previous run, or run step by step: the model splits the task into 2–6 steps that run one after another in the same copy, each with its own attempts and checks; a failed step stops the rest. Measured against it: on 3 multi-file tasks, 2 runs each, one run solved 4 of 6 and step mode 2 of 6, taking 2–4 times longer (`bench/modes_ab.py`), so it is off by default.
- **Convenience.** Windows notification when a job ends, edits open in VS Code, desktop shortcuts, a browser chat without the terminal (`chat.bat`).
- **Chat**, benchmarks, profile tuning, model and build updates with rollback.

## Requirements

- Windows 10/11 x64. Linux x86-64: the release archive `imurd-ai-<version>-linux-x64.tar.gz` contains its own Python 3.12, so `tar xzf` it and run `./start.sh` (`./chat.sh` for the browser chat); a copy of the repository also works through `start.sh`, which then creates `.venv`. Both archives update themselves in one step from the **Updates** tab; macOS is covered by CI only, nobody has tried it on a real Mac
- Python is not needed for the portable archive. From source: Python 3.12 in `PATH`
- For coding tasks: [Git](https://git-scm.com) and the OpenCode CLI 2.x (tested with 2.0.15). When they are missing, the button **Install Git and OpenCode** downloads official archives of pinned versions (the same OpenCode file the program was measured with, a baseline build for processors without AVX2), checks their SHA-256 and unpacks them into the program's `companions` folder. The system is not changed, and your own copies in `PATH` come first. On Linux and macOS it installs only OpenCode
- Optional: Docker Desktop with Linux containers, to run tests of Python projects without third-party packages in an isolated container

## Quick start

1. Download `imurd-ai-<version>-win64.zip` from [Releases](https://github.com/imurd/imurd-ai/releases) and unpack it. It contains an embedded Python and all dependencies. Or clone the repository: then `start.bat` creates `.venv` on first launch.
2. Run `imurd.exe` (in a clone: `start.bat`). It is a small launcher that starts the embedded Python in its console; `imurd.exe --version` prints the version. The archive is not signed yet, so Windows may say "Windows protected your PC": click **More info** → **Run anyway**. To make sure the archive was not replaced, compare its SHA-256 (`certutil -hashfile imurd-ai-<version>-win64.zip SHA256`) with the `.sha256` file of the release. On first launch it creates `settings.json` from `settings.example.json`.
   Once a day the program asks GitHub for the list of releases (no data about your computer is sent) and names a newer version on the **Updates** tab. `"check_app_updates": false` in `settings.json` turns it off. **Update to …** does the rest in two presses: it downloads the archive, checks the SHA-256 GitHub publishes for it, unpacks it next to the current folder, copies `settings.json`, the state and the measurements, moves `models`, `versions`, `jobs` and the installed tools (a rename on the same disk, no copying), rewrites paths that pointed into the old folder and starts the new version. A failed move is undone. The old folder keeps its settings and can be deleted once the new one works. On Linux the new version takes over the same terminal. This works from the version after 2.7-beta.3; a copy of the repository is updated with `git pull`.
3. Open the **Model** tab → **Setup for this computer** and press **Download and set up**. This installs llama.cpp, downloads the recommended model and creates a profile.
4. Ask something in the **Chat** tab (it is kept in `chat.json` between runs; above the question you can add up to 10 files of the project from the **Task** tab to ask about them; together they get about half of the context window, small files whole and long ones cut to their beginning — `.env`, keys and other secrets are never offered), or open the **Task** tab, choose your project folder, describe the task and run it.

Keys: `F5` launch settings · `F6` rescan models and builds · `F8` cancel · `F2` language (from the next start) · `Ctrl+Q` quit and stop the server.

## Which model for which machine

The wizard decides on the spot from detected memory. Typical results:

| Machine | Build | Recommended model | Context |
|---|---|---|---|
| 4 GB RAM | CPU | Qwen3.5-0.8B Q8_0 | 4K |
| 8 GB RAM, integrated graphics | CPU | gemma-4-E2B Q4_0 (chat and short answers, too weak for coding tasks) | 24K, q8_0 KV |
| 12 GB RAM, no GPU | CPU | gemma-4-E4B Q4_0 | 24K, q8_0 KV |
| 16 GB RAM, no GPU | CPU | gemma-4-E4B Q4_0 | 32K, q8_0 KV |
| 16 GB RAM + 6 GB NVIDIA | CUDA 12 | gemma-4-26B-A4B Q4_0 (MoE) | 24K, q8_0 KV |
| 16 GB RAM + 8 GB NVIDIA | CUDA | Qwen4-35B-A3B GSQ-RCO Q3_K of ISTA-DASLab (MoE) | 24K, q8_0 KV |
| 32 GB RAM + 8 GB GPU | CUDA / Vulkan | Qwen4-35B-A3B GSQ-RCO Q3_K of ISTA-DASLab (MoE) | 32K |

The Qwen4 quant of [ISTA-DASLab](https://huggingface.co/ISTA-DASLab) (IST Austria) is the one catalog model not from ggml-org: on 30 small agent tasks it solved 28 with the MTP speed-up, at about two minutes a task on an RTX 4070 Laptop, against 28 for the ggml-org Qwen4 Q4_K_M at six. Its n-gram table (20 GiB) stays on disk and is read a few rows per token, so it needs an SSD but only about 15.5 GiB of memory. ISTA keeps that table once in `ngram/` for all its quantizations; the program downloads it as the second part of the model, under the name llama.cpp looks for. Machines with 16 GB RAM have not been measured with it.

Mixture-of-experts models read only a few billion parameters per token, so they stay usable with most weights in system RAM.

**MTP speed-up** on the **Model** tab lets a model with a multi-token-prediction layer guess its next few tokens and check them in one pass. Every guess is checked by the model, so the quality stays the same; the wording may differ a little from an answer without it, since checking a batch of tokens rounds slightly differently. Measured ×1.35–1.46 at `mtp_draft` 3 on an RTX card with the MoE experts in system memory. The layer is inside the file (Qwen3.8 of Empero, the ISTA-DASLab quants) or beside it as `mtp-*.gguf` (ggml-org); the line under the switch says which. It is on by default: on 30 agent tasks with ISTA Q3_K it solved 28 against 26 without it, and the tasks ran 11–13 % faster; untick it if your hardware gets slower. `"mtp": false` and `"mtp_draft"` (default 3) in `settings.json`. A profile with its own `--spec-type` or `--model-draft` is left alone.

**Repeat guessing** (n-gram drafting) works with every model, with or without MTP: the server guesses the next tokens from text already in the conversation, which pays off when an agent gives back a file with a small change. Measured on an RTX 4070 Laptop: a rewritten file came 6.1 times faster on gemma-4-E4B (64 → 390 tokens/s) and 2 times on ISTA Q3_K, 1.33 times on top of MTP; new text kept its speed. It is on by default; `"ngram": false` in `settings.json` turns it off.

With thinking on in the chat, thinking may take three quarters of the answer limit; then llama.cpp closes it and the model answers, instead of spending the whole limit on thoughts.

**Other models…** inside the wizard searches GGUF repositories on Hugging Face, by default only from authors who publish working conversions (ggml-org, unsloth, bartowski, lmstudio-community, Qwen, google, mistralai, microsoft). A repository shows its GGUF quantizations with the same ✓ + ~ × marks, and the chosen file gets a short card: size, what it is good for, the memory it needs, the quantization, the license. A model published in several parts is one entry and is downloaded whole. If the repository has an `mmproj` file, it comes along and the model understands pictures: send them in the browser chat (**Open in browser**). Files that do not fit and gated repositories are not downloaded; a warning appears when the installed llama.cpp build does not name the model's architecture. The download is checked against the SHA-256 Hugging Face publishes. **Add file** registers your own `.gguf` by path: it stays where it is, and removing it from the list never deletes it.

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
- **Project checks** (local, same consent) run the commands listed in backticks under `## Checks` in `AGENTS.md`, or, without that section, the ones found in the project: `lint`, `typecheck`, `test` and `build` scripts of `package.json`, `ruff check .`, pytest or unittest, `cargo test`, `go test ./...`. They run in order until the first failure, and the output goes back to the agent. npm checks need the packages installed in the source project: the program copies its `node_modules` once per job, puts the copy in place only while it runs the checks and deletes it at the end, so the agent's code cannot damage your project's packages; the agent itself never runs npm. The task wizard writes the found commands into the `Checks` section. When the project has a web page (see **Preview**) and Edge, Chrome or Chromium is installed, the program opens it headless after the checks; errors in the page console (`Uncaught…`, `Error`, `Failed to load` and the like) go back to the agent like failing tests.
- Each job records its time, attempts, prompt and generated tokens, test outcome and patch size in `jobs\<run>\status.json`.
- **Preview** shows a web project before you apply it. A `dev`, `start` or `preview` script of `package.json` is started (packages come from a temporary copy of the source's `node_modules`); otherwise `index.html` from the root, `public`, `dist`, `build`, `docs` or `site` is served. Headless Edge, Chrome or Chromium with an empty profile takes screenshots at 1280 and 390 pixels, the page's console messages are collected, and the server is stopped. The images are in `jobs\<run>\preview`. Starting a dev server runs project code, so use it with projects you trust.
- **Apply to project…** applies `changes.patch` to your folder only after `git apply --check` succeeds and you confirm. A patch that touches protected paths from the `Do not touch` section or `AGENTS.md` is refused, also for failed and interactive jobs. The confirmation warns when the job failed or its tests did not pass.
- **Undo apply…** takes the applied patch back out, also after the copy is gone. If those files changed since, it refuses and changes nothing.

## What to expect from a local model

The program shows this hint for the chosen model in the setup wizard and on the **Task** tab:

| Model | RAM without a GPU | Good for | Not for |
|---|---|---|---|
| 0.8B, E2B | 4–8 GB | checking that everything starts, short questions | coding tasks |
| 4B, E4B | 12–16 GB | chat, explaining code, an edit in one file | new apps, edits across files; it may invent facts |
| 12B | 8 GB GPU | edits in one or two files, tests from a description | large refactoring |
| 20B, 26B, 35B | 24 GB and more | small edits, tests, simple pages and programs | large refactoring, servers and security without human review |

This is a guide by model size. Measurements on 30 small agent tasks exist for the 35B-A3B models: the ISTA Q3_K of Qwen4 28 with MTP (26 without), the ggml-org Qwen4 Q4_K_M 28, the Qwen3.8 distill of Empero 20–21; and, few, for Qwen3.5-4B.

A 35B MoE model at 4-bit is useful for scaffolding, tests from a specification, small focused edits and documentation. Multi-file refactoring and long agentic sessions are much less reliable than with frontier cloud models. The context window is also much smaller in practice: OpenCode alone uses about 8.5K tokens of a 32K window. Use a 64K profile (`Coding 64K`) for larger tasks and keep each task small and explicit. Jobs need a window of at least 24K with OpenCode (its own prompt and tools take about 9K, and in a 16K window it compacts at once, which a small model fails at) and 12K with the experimental pi harness; they refuse to start with less. The profile for weak PCs uses 24K with a q8_0 KV cache when memory allows.
