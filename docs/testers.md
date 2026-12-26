# A note for testers

Thank you for testing Iskin. We need most the computers the program has not run on yet: 8 or 16 GB of memory, no video
card, an integrated Intel or AMD video card, an AMD video card, and Linux on a real computer. The test takes 30–60
minutes, plus the time to download a model.

## Before you start

- You need 5–40 GB of free space: the model size depends on the computer's memory; the program shows it before the
  download.
- The program works on a copy of a project and brings the edits over only after a yes. Still, test it on a practice
  folder, not on a real project.
- If something goes wrong, do not fix it yourself: write down what was on the screen and go on.

## What to do

1. **Install.** Download the archive from [Releases](https://github.com/imurd/imurd-ai/releases), extract it (right
   click → "Extract All…") and run `imurd.exe`, on Linux `./start.sh`. Note whether Windows showed a warning and whether
   you got past it.
2. **First start.** The program installs llama.cpp and offers a model. Take a picture of the top line of the screen or
   copy it: it has the version, the video card and the memory. Note which model was offered, its size and how long the
   download took; if it broke off, whether it went on.
3. **The practice task.** Agree to see how the program works. Note how many minutes it took and how it ended: whether
   the tests passed.
4. **Chat.** On the start screen press `c`. A chat opens in the browser: ask something simple, such as "Explain what
   recursion is". Note how many seconds passed before the answer began and how fast it was typed.
5. **A code question of your own.** If you like: in a terminal go to a practice folder with a couple of files, run
   `imurd` and press Enter. Ask the agent for something small: "add a check for an empty list". Note whether it managed.
6. **Diagnostics.** Run `diagnostics.bat` (on Linux `diagnostics.sh`) from the program's folder and copy its output.
   It holds no personal data: only versions, the programs found and the video card.

## What to send

Open a [new issue on GitHub](https://github.com/imurd/imurd-ai/issues/new?template=tester-report.md) with the
"Tester report" template and fill it in. Most important:

- the top line of the start screen and the diagnostics output;
- which model, and how many minutes each step took;
- what went wrong: what you pressed, what you expected, what you saw; a screenshot helps most.

## What not to send

- The `jobs\` folder: it holds copies of your projects with their code.
- Whole logs from `logs\`: they have the paths of your user folder. If a log is asked for, first replace your user name
  in the paths with `USER`.
- `settings.json`: it may hold your Exa key for web search.
