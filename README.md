# imurd AI (beta)

[Русская версия](README.ru.md)

A program that runs an AI model on your own computer: no cloud, no account, no fees. It picks a model that fits your hardware, downloads it and sets it up. You can chat with the model or give it a coding task: the agent works on a **copy** of your project, and its edits reach your project only after you review and accept them.

The interface is in English or Russian: it follows the language of your system, `F2` switches it. Models run with [llama.cpp](https://github.com/ggml-org/llama.cpp); coding tasks are done by the [OpenCode](https://opencode.ai) agent.

> **This is a beta.** Review the edits before you apply them. Checks run code the agent wrote; on Windows and Linux they run isolated, without network and without access to your files.

## What you need

- Windows 10 or 11, 64-bit, or Linux x86-64 with glibc 2.17 or newer (Ubuntu, Debian, Fedora and the like): the archive `imurd-ai-…-linux-x64.tar.gz` brings its own Python, unpack it and run `./start.sh`. macOS works from source but has not been tried yet.
- At least 8 GB of RAM, 16 GB is better. A GPU is optional but makes it faster.
- No Python to install: it comes in the archive.

## Getting started

1. Download `imurd-ai-<version>-win64.zip` from [Releases](https://github.com/imurd/imurd-ai/releases) and unpack it into any folder.
2. Run `imurd.exe`. The archive is not signed yet, so Windows may say "Windows protected your PC": click **More info** → **Run anyway**.
3. Open **Model** → **Setup for this computer** → **Download and set up**. The program installs llama.cpp, downloads a model that fits and sets it up. To pick another one, open **Other models…** and search Hugging Face.
4. Ask something on the **Chat** tab. Or open **Task**, choose your project folder, describe the task in your own words and run it.

The chat is kept between runs, and a question can carry up to ten files of the chosen project (secrets and passwords are never offered). A model with a multi-token-prediction layer answers faster: the **MTP speed-up** on the **Model** tab is on by default and gave ×1.35–1.46 in generation here.

When a new version comes out, the **Updates** tab offers **Update to …**: the program downloads it, checks its SHA-256, moves your settings, models, builds and jobs over and starts it. The old folder stays until you delete it.

## What it looks like

Setup for this computer: the program found the GPU and memory and offers a model that fits.

![Setup for this computer](docs/img/model-en.png)

**Other models…**: a Hugging Face search with a card for each file — the memory it needs, whether it fits this PC, the license.

![Other models](docs/img/other-models.png)

Launch parameters without a command line: the context window, threads, GPU layers, MoE experts, the cache. Each field has a hint and the llama-server key, and the program builds the argument line itself.

![Launch parameters](docs/img/settings-en.png)

![Server arguments](docs/img/settings-args.png)

A task: the project folder, the task in your own words and how to check the edits.

![Task](docs/img/task-en.png)

The outcome of a task: the agent fixed a bug in a copy of the project, the tests passed isolated, and the edits wait for your decision.

![Task outcome](docs/img/outcome.png)

Chat with the local model: it is kept between runs, and a question can carry files of the project.

![Chat](docs/img/chat-en.png)

## What to expect from the model

| Model | Memory | Good for | Not for |
|---|---|---|---|
| 0.8B | 4–8 GB | checking that everything works, short questions | coding tasks |
| 4B | 12–16 GB | chat, explaining code, an edit in one file | new apps, edits across files |
| 12B | 8 GB GPU | edits in one or two files, tests | large refactoring |
| 20B–35B | 24 GB and more | small edits, tests, simple pages and programs | large refactoring, servers and security without human review |

Measured on 30 small agent tasks with hidden tests (RTX 4070 Laptop, 8 GB, 32 GB RAM): Qwen4-35B-A3B GSQ-RCO Q3_K of ISTA-DASLab, which the program recommends for such a machine, solved 28 at about two minutes a task with MTP; the ggml-org Qwen4 Q4_K_M also 28, at six.

A local model is weaker than cloud models: keep each task small and clear.

## More

[The full guide](docs/guide.md): how the model is chosen, how tasks are isolated, project checks, preview, applying and undoing edits, models from LM Studio and Ollama, settings and measurements.

## Development

`run-checks.bat` runs all self-checks (`check*.py`). They need no GPU: mock servers and a stub agent stand in. The same checks run in GitHub Actions on Windows, Linux and macOS.

## License

Author: Anatoli Drumi. [MIT](LICENSE). llama.cpp, OpenCode, Textual and the models have their own licenses. Check each model's license on its Hugging Face page before use. This project is not affiliated with llama.cpp, OpenCode or the model authors.
