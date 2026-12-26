"""Project copies and command execution. The source changes only through apply_patch after confirmation."""

import i18n
from i18n import tr
import fnmatch
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from datetime import datetime
import psutil
import children
import system
import packages
import sandbox

BASE = Path(__file__).resolve().parent
RUNS = BASE / "jobs"
# Personal like settings.json: in IMURD_HOME when it is set (core.HOME).
PREF = Path(os.environ.get("IMURD_HOME") or BASE) / "projects.json"
MODES = {
    "read": tr("Анализ"),
    "assist": tr("Интерактивно"),
    "dev": tr("Разработка"),
    "docker": tr("Авто · тесты Docker"),
}
SKIP = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".opencode",
    ".claude",
    ".agents",
    ".pi",
    ".ssh",
    ".aws",
    ".vscode",
    ".idea",
    ".tox",
}
# Build output and tool folders. Only skipped at the project root: app/models or src/build are usually source code.
ROOT_SKIP = {"logs", "jobs", "versions", "dist", "build", "target"}
EXCLUDE = {
    "opencode.json",
    "opencode.jsonc",
    "state.json",
    "projects.json",
    "credentials.json",
    "secrets.json",
    "id_rsa",
    "id_ed25519",
    "localai_job.md",
    # Passwords and tokens of package registries, git and the web server; private keys of ssh.
    ".npmrc",
    ".pypirc",
    ".netrc",
    "_netrc",
    ".git-credentials",
    ".htpasswd",
    "id_dsa",
    "id_ecdsa",
    "id_ecdsa_sk",
    "id_ed25519_sk",
}
# Key stores and password databases.
SECRET_SUFFIX = {".p12", ".jks", ".keystore", ".kdbx", ".ppk", ".asc", ".gpg"}
# Config files named after secrets: secrets.yaml, service-account.json, db-credentials.toml.
SECRET_NAME = re.compile(
    r"(secret|credential|service[-_]?account|private[-_]?key).*\.(json|ya?ml|toml|ini|txt|xml)$", re.I
)
NOCHANGE = tr("Агент не изменил файлы")
NOWRITE = tr(
    "\n\nВ прошлый раз ты не изменил ни одного файла. Если задание требует правок, запиши их в файлы проекта инструментами редактирования, а не в ответе."
)
# OpenCode reads config, skills and instructions from these paths of the project folder: written by the agent they
# would change its rights or behaviour. They never leave the copy, the agent may not write them, and AGENTS.md keeps
# the list of protected files.
CONFIG = ["opencode.json", "opencode.jsonc", ".opencode/", ".claude/", ".agents/", ".pi/"]
# Acceptance checks written before the agent starts (rescue.py): in the baseline, never in a patch, not for the agent to change.
ACCEPT_PY = "imurd_accept.py"
ACCEPT_JS = "imurd_accept.js"
ACCEPT_CHECK = "python -B -m unittest -v imurd_accept"
GUARDED = [*CONFIG, "AGENTS.md", ACCEPT_PY, ACCEPT_JS]
NOPATCH = [":!" + p.rstrip("/") for p in [*CONFIG, "LOCALAI_JOB.md", ".imurd-delete"]]
BINARY = {
    ".log",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".pem",
    ".key",
    ".pfx",
    ".gguf",
    ".safetensors",
    ".pt",
    ".pth",
    ".onnx",
    ".dll",
    ".exe",
    ".zip",
    ".pyc",
}


def private(f):
    """True for a file that never leaves the project: secrets, key stores, databases, models, binaries, links."""
    name = f.name.lower()
    return (
        name in EXCLUDE
        or name.startswith(".env")
        or f.suffix.lower() in SECRET_SUFFIX
        or SECRET_NAME.search(f.name)
        or f.suffix.lower() in BINARY
        or f.is_symlink()
        or not f.is_file()
    )


def skipped(path, root, d):
    """True for a folder of tools, caches or build output that the copy leaves out."""
    return (
        d.lower() in SKIP
        or (path == root and d.lower() in ROOT_SKIP)
        or (path / d).is_symlink()
        or getattr(os.path, "isjunction", lambda _: False)(path / d)
    )


def copy_sources(src, dst):
    src = src.resolve()
    if not src.is_dir() or src.parent == src or src == Path.home() or src == BASE or src in BASE.parents or src == RUNS:
        raise ValueError(tr("Выберите отдельный каталог проекта"))
    if src in dst.resolve().parents:
        raise ValueError(tr("Папка запуска находится внутри источника"))
    dst.mkdir(parents=True)
    total = count = 0
    for folder, dirs, files in os.walk(src):
        path = Path(folder)
        dirs[:] = [d for d in dirs if not skipped(path, src, d)]
        for name in files:
            f = path / name
            if private(f):
                continue
            count += 1
            total += f.stat().st_size
            if count > 20000 or total > 512 * 1024 * 1024:
                raise ValueError(tr("Копия превышает 512 MiB или 20000 файлов. Выберите подкаталог."))
            dest = dst / f.relative_to(src)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, dest)
    return count


# Exact commands: arguments such as --basetemp or -p would let the test runner delete folders or load any module.
TESTS = {
    "unit": [f"{py} -m unittest{tail}" for py in ("python", "py") for tail in ("", " -v", " discover", " discover -v")],
    "pytest": [f"{py}pytest{tail}" for py in ("python -m ", "py -m ", "") for tail in ("", " -q", " -x", " -x -q")],
}
LOCAL_TESTS = ("unit", "pytest", "project")
# Package managers need node_modules, which the copy never has: these checks run only after the agent, from the program.
NODE = ("npm ", "npx ", "pnpm ", "yarn ")


def test_commands(mode, test, checks=()):
    """Commands the agent may run itself. Only with local tests the user has allowed: they execute project code."""
    if mode != "dev":
        return []
    if test == "project":
        return [c for c in checks if not c.startswith(NODE)]
    return TESTS.get(test, [])


def section(agents_md, heading):
    """Lines under the headings that match the regular expression heading."""
    out = []
    inside = False
    for line in agents_md.splitlines():
        if line.startswith("#"):
            inside = bool(re.match(r"#+\s*(" + heading + ")", line, re.I))
        elif inside:
            out.append(line)
    return out


def project_checks(folder, agents_md=None):
    """Commands that check the project. The 'Проверка' section of AGENTS.md decides; without it they are found from
    the project files: package.json scripts, ruff, pytest or unittest, cargo, go."""
    if agents_md is None:
        agents_md = (
            (folder / "AGENTS.md").read_text(encoding="utf8", errors="replace")
            if (folder / "AGENTS.md").is_file()
            else ""
        )
    listed = [c.strip() for line in section(agents_md, r"Проверк|Checks?\b") for c in re.findall(r"`([^`\n]+)`", line)]
    if listed:
        return list(dict.fromkeys(listed))
    out = []
    package = folder / "package.json"
    if package.is_file():
        try:
            scripts = json.loads(package.read_text(encoding="utf8")).get("scripts") or {}
        except ValueError:
            scripts = {}
        for name in ("lint", "typecheck", "test", "build"):
            # npm init writes a test script that only fails.
            if name in scripts and "no test specified" not in str(scripts[name]):
                out.append("npm test" if name == "test" else "npm run " + name)
    pyproject = (
        (folder / "pyproject.toml").read_text(encoding="utf8", errors="replace")
        if (folder / "pyproject.toml").is_file()
        else ""
    )
    if "[tool.ruff" in pyproject or (folder / "ruff.toml").is_file() or (folder / ".ruff.toml").is_file():
        out.append("ruff check .")
    if "[tool.pytest" in pyproject or (folder / "pytest.ini").is_file() or (folder / "conftest.py").is_file():
        out.append("python -m pytest -q")
    elif has_python_tests(folder):
        out.append("python -m unittest discover")
    if (folder / "Cargo.toml").is_file():
        out.append("cargo test")
    if (folder / "go.mod").is_file():
        out.append("go test ./...")
    return out


def has_python_tests(folder):
    """A test_*.py or *_test.py outside the skipped folders; stops at the first one, as the form asks it often."""
    for path, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d.lower() not in SKIP and not (Path(path) == folder and d.lower() in ROOT_SKIP)]
        if any(f.endswith(".py") and (f.startswith("test_") or f.endswith("_test.py")) for f in files):
            return True
    return False


def check_args(command, root, folder):
    """argv for one check: python and ruff of the project's environment, the system shell for the rest."""
    python = project_python(root)
    if command.startswith("python "):
        command = subprocess.list2cmdline([python]) + command[6:]
    elif command.startswith("ruff "):
        ruff = system.venv_tool(python, "ruff")
        if ruff.is_file():
            command = subprocess.list2cmdline([str(ruff)]) + command[4:]
    return system.shell(command)


def attach_modules(folder, root, report=lambda m: None, abort=None):
    """The job's own copy of the source's node_modules, in place while the program runs npm. Returns its path or None."""
    try:
        source = Path((root / "source.txt").read_text(encoding="utf8").strip())
    except OSError:
        return None
    return packages.attach(source, folder, root, report, abort)


def protected(agents_md):
    """Paths and masks in backticks from the 'Нельзя' section of AGENTS.md: the agent must not change them."""
    out = []
    for line in section(agents_md, "Нельзя|Не трогать|Запрещено|Do not"):
        for item in re.findall(r"`([^`\s]+)`", line):
            if (
                ("/" in item or "." in item or "*" in item)
                and ".." not in item
                and not item.startswith(("/", "\\"))
                and ":" not in item
            ):
                out.append(item.removeprefix("./"))
    return list(dict.fromkeys(out))


def project_python(root):
    """Interpreter for local tests: the project's own virtual environment has its dependencies and pytest.
    Then the system python; the one of this program is the last resort, it has only Textual and psutil."""
    try:
        source = Path((root / "source.txt").read_text(encoding="utf8").strip())
    except OSError:
        source = None
    for venv in (".venv", "venv", "env"):
        exe = system.venv_python(source / venv) if source else None
        if exe and exe.is_file():
            return str(exe)
    found = shutil.which("python") or shutil.which("python3")
    # The Microsoft Store alias in WindowsApps opens the Store instead of running Python.
    if found and "windowsapps" not in found.lower():
        return found
    return sys.executable


def touched_protected(folder, patterns):
    """Changed files of the copy that match a protected path or mask."""
    if not patterns:
        return []
    names = (
        git(folder, "-c", "core.quotePath=false", "status", "--porcelain", "--untracked-files=all")
        .decode(errors="replace")
        .splitlines()
    )
    files = [n[3:].split(" -> ")[-1].strip('"') for n in names]
    return matching(files, patterns)


def matching(files, patterns):
    hit = lambda f, p: fnmatch.fnmatch(f, p) or f == p.rstrip("/") or f.startswith(p.rstrip("/") + "/")
    return [f for f in files if any(hit(f, p) for p in patterns)]


def guarded(folder):
    """Files the agent must not change: the protected paths of AGENTS.md as it was at the baseline, AGENTS.md itself
    and the OpenCode config. The baseline version counts: the agent could have removed the 'Нельзя' section."""
    try:
        agents = git(folder, "show", "baseline:AGENTS.md").decode("utf8", errors="replace")
    except ValueError:
        agents = ""
    return [*GUARDED, *protected(agents)]


def config_written(folder):
    """OpenCode config files in the copy other than ours. The copy never gets them from the source, so the agent wrote
    them. Checked on disk: a .gitignore of the project could hide them from git status."""
    return [
        name
        for name in ("opencode.json", "opencode.jsonc", ".opencode", ".claude", ".agents", ".pi")
        if (folder / name).exists()
    ]


# Commands that only read the copy, allowed without a question in every mode: in a job a refusal only costs a turn. Whole commands
# only: OpenCode checks each part of "a && b" on its own, but a pattern with * would also pass "git status > file"
# or a path outside the copy, which its rule for outside folders does not see in commands (both tried on 2.0.15).
# Tests and builds are not here: they run code the model wrote, with the person's rights.
READ_ONLY = [
    "git status",
    "git diff",
    "git diff --stat",
    "git diff --cached",
    "git log",
    "git log --oneline",
    "git branch",
    "git --version",
    "ls",
    "ls -la",
    "ls -R",
    "dir",
    "pwd",
    "python --version",
]


def settings(model, url, ctx, mode, test="no", locked=(), checks=(), web=False, live=False):
    # Edits go into the copy, OpenCode's rule keeps them inside it, and the source changes only after a yes: a question
    # for every edit protects nothing.
    access = "deny" if mode == "read" else "allow"
    rules = [
        dict(action=k, resource="*", effect=v)
        for k, v in [
            ("external_directory", "deny"),
            ("edit", access),
            ("shell", "ask" if mode == "assist" else "deny"),
            # Reading a web page sends its address, and whatever the model puts in it, to the site; a search sends
            # its words to Exa: only in the interactive mode, when the person allowed it, and each one is asked for.
            ("webfetch", "ask" if web and mode == "assist" else "deny"),
            ("websearch", "ask" if web and mode == "assist" else "deny"),
            ("subagent", "deny"),
            # execute runs scripts with fetch: network access past the two rules above. It also costs 10K characters per
            # request, and small models keep calling it to run the tests, which it cannot do.
            ("execute", "deny"),
            # Nobody answers questions in a job: OpenCode dismisses them and ends the run with an error.
            ("question", "allow" if mode == "assist" else "deny"),
        ]
    ]
    # Later rules override earlier ones, as with the protected files below. With imurd-check a job runs the tests
    # isolated through it, not as the commands themselves with the person's rights.
    tests = [] if live else test_commands(mode, test, checks)
    # imurd-run with the checks: the same sandbox, for the commands the agent writes itself.
    own = [LIVE, *([RUN] if access == "allow" else [])] if live else []
    for command in [*READ_ONLY, *tests, *own, *([RM] if access == "allow" else [])]:
        rules.append(dict(action="shell", resource=command, effect="allow"))
    for name in [*GUARDED, "LOCALAI_JOB.md", ".git/", *locked]:
        rules.append(dict(action="edit", resource=name, effect="deny"))
        if name.endswith("/"):
            rules.append(dict(action="edit", resource=name + "*", effect="deny"))
    return {
        "providers": {
            "localllm": {
                "name": "imurd",
                "package": "@opencode/ai/providers/openai-compatible",
                "settings": {"baseURL": url + "/v1"},
                "models": {
                    model: {
                        "name": f"{model} · {ctx // 1024}K",
                        "limit": {"context": ctx, "output": min(16384, ctx // 4)},
                    }
                },
            }
        },
        "model": "localllm/" + model,
        "compaction": {"auto": True},
        # One tool's output at most a quarter of the window, about ctx bytes: four web pages at OpenCode's own limit
        # came to 42K tokens in a 32K window, and the server refused the request. A longer output is cut, and the
        # agent reads the rest in parts.
        "tool_output": {"max_bytes": ctx},
        # OpenCode 2 reads these under experimental and drops a top-level "policies" without a word.
        "experimental": {
            "policies": [
                dict(action="provider.use", resource=k, effect=v) for k, v in [("*", "deny"), ("localllm", "allow")]
            ]
        },
        # The search built into OpenCode: Exa, without a key.
        "websearch": {"provider": "exa"} if web and mode == "assist" else False,
        "permissions": rules,
    }


def git(folder, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    p = subprocess.run(
        [
            "git",
            "-c",
            "core.hooksPath=" + str(folder.parent / "no-hooks"),
            "-c",
            "core.autocrlf=false",
            "-c",
            "core.quotePath=false",
            *args,
        ],
        cwd=folder,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=60,
    )
    if p.returncode:
        raise ValueError(p.stderr.decode(errors="replace")[-800:])
    return p.stdout


def last_run(source):
    """Latest run of this project with edits that were not applied to it. A continuation starts from them."""
    target = str(Path(source).resolve()).lower()
    for root in sorted(RUNS.glob("*/source.txt"), reverse=True):
        root = root.parent
        try:
            if str(Path((root / "source.txt").read_text(encoding="utf8").strip()).resolve()).lower() != target:
                continue
        except OSError:
            continue
        if (root / "applied.txt").exists() or not copy_folder(root).is_dir():
            return None
        patch = root / "changes.patch"
        return root if patch.exists() and patch.stat().st_size else None
    return None


# Folders and files of a run folder next to the copy: a project of that name gets the copy "project".
RUN_NAMES = {"project", "opencode-home", "no-hooks", "preview", "history", "node_modules", "node_modules.part"}


def copy_name(source):
    """The copy is named as the project folder: OpenCode shows its name, and the runs of one project are easy to tell
    apart. 'project' when the name is taken by the run folder itself or is not a plain name."""
    name = Path(str(source)).name
    if (
        not name
        or name.startswith(".")
        or name.lower() in RUN_NAMES
        or name.lower().endswith((".txt", ".json", ".patch", ".md", ".log"))
    ):
        return "project"
    return name


def project_id(source):
    return "imurd-" + hashlib.sha1(str(Path(source).resolve()).lower().encode("utf8")).hexdigest()[:16]


def history_dir(source):
    """OpenCode's data (sessions, their messages) of a project: kept by imurd, one folder a project, never in the
    person's own OpenCode store."""
    return Path(os.environ.get("IMURD_HOME") or BASE) / "history" / (copy_name(source) + "-" + project_id(source)[6:14])


def history(root):
    """history_dir of the project of a run; None for a run folder without its source."""
    try:
        source = (root / "source.txt").read_text(encoding="utf8").strip()
    except OSError:
        return None
    return history_dir(source)


def conversations(source, limit=20):
    """The OpenCode conversations of a project, newest first: dict(id, title, updated (seconds), folder, first,
    messages, files). folder is the copy the conversation worked in, None once it was removed: a conversation reopens
    in its own copy, since OpenCode keeps working in the folder a session started in, whichever folder it is opened
    from. first is the person's first message, messages the count of theirs, files the files OpenCode counted as
    edited (None when it did not). Conversations without a message of the person are left out: nothing to go back
    to."""
    db = history_dir(source) / "opencode" / "opencode.db"
    if not db.is_file():
        return []
    try:
        with sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True, timeout=2) as c:
            rows = c.execute(
                "select s.id, s.title, s.directory, s.time_updated, s.summary_files, count(m.id),"
                " (select data from session_message f where f.session_id = s.id and f.type = 'user'"
                " order by f.seq limit 1)"
                " from session_v2 s join session_message m on m.session_id = s.id and m.type = 'user'"
                " where s.project_id = ? and s.parent_id is null and s.time_archived is null"
                " group by s.id order by s.time_updated desc limit ?",
                (project_id(source), limit),
            ).fetchall()
    except sqlite3.Error:
        return []
    out = []
    for sid, title, directory, updated, files, messages, data in rows:
        folder = Path(directory or "")
        alive = bool(directory) and folder.is_dir() and (folder.parent / "source.txt").is_file()
        out.append(
            dict(
                id=sid,
                title=title or "",
                updated=(updated or 0) / 1000,
                folder=folder if alive else None,
                first=job_task(folder) if first_words(data).startswith(JOB_START) else first_words(data),
                messages=messages,
                files=files,
            )
        )
    return out


JOB_START = "Read LOCALAI_JOB.md"


def job_task(folder):
    """The task of a run of t, for its conversation: the agent's first message there is the program's, not the
    person's. '' once the run folder is gone."""
    try:
        return " ".join((Path(folder).parent / "1-task.md").read_text(encoding="utf8").split())
    except OSError:
        return ""


def first_words(data):
    """The text of a message of the person from OpenCode's JSON, on one line: '' when it has none."""
    try:
        text = json.loads(data or "{}").get("text") or ""
    except (ValueError, AttributeError):
        return ""
    text = " ".join(str(text).split())
    # A message sent from a command line comes in quotes.
    return text[1:-1].strip() if len(text) > 1 and text[0] == text[-1] == '"' else text


def reopen(folder, model, url, ctx, web=False):
    """A copy opened again for its conversation: OpenCode's config of today's model, window and web option."""
    agents = folder / "AGENTS.md"
    locked = protected(agents.read_text(encoding="utf8", errors="replace")) if agents.exists() else []
    try:
        source = Path((folder.parent / "source.txt").read_text(encoding="utf8").strip())
    except OSError:
        source = folder
    live = freeze_checks(folder.parent, source if source.is_dir() else folder)
    (folder.parent / "opencode.json").write_text(
        json.dumps(
            settings(model, url, ctx, "assist", locked=locked, web=web, live=live), ensure_ascii=False, indent=2
        ),
        encoding="utf8",
    )
    return folder


def copy_folder(root):
    """The copy of the project in a run folder; runs before named copies have it as 'project'."""
    try:
        named = root / copy_name((root / "source.txt").read_text(encoding="utf8").strip())
    except OSError:
        return root / "project"
    return named if named.is_dir() else root / "project"


def prune(applied_days=7, any_days=30):
    """Removes old project copies; patch, answers and status of each run stay. A copy is up to 512 MiB."""
    now = time.time()
    removed = 0
    # Copies of packages live as long as their job; these were left by a crash.
    for left in [*RUNS.glob("*/" + packages.NAME), *RUNS.glob("*/" + packages.NAME + ".part")]:
        try:
            packages.remove(left)
        except OSError:
            pass
    for left in RUNS.glob("*/" + sandbox.GRANTS):
        sandbox.release(left.parent)
    for root in [copy_folder(r) for r in RUNS.glob("*") if r.is_dir()]:
        if not root.is_dir():
            continue
        try:
            age = (now - root.parent.stat().st_mtime) / 86400
            if age > any_days or (age > applied_days and (root.parent / "applied.txt").exists()):
                # A node_modules link left by a crash points into the source: remove the link, never its contents.
                link = root / "node_modules"
                if packages.is_link(link):
                    packages.remove(link)
                # Git marks its objects read-only; rmtree cannot delete them on Windows without this.
                shutil.rmtree(root, onexc=lambda f, p, e: (os.chmod(p, 0o666), f(p)))
                removed += 1
        except OSError:
            continue
    return removed


def prepare(
    source,
    model,
    url,
    ctx,
    mode,
    task,
    report,
    test="no",
    agents="",
    previous=None,
    facts=False,
    harness="opencode",
    accept=False,
    web=False,
):
    if not shutil.which("git"):
        raise ValueError(tr("Не найден Git. Его можно установить кнопкой на вкладке «Задача»."))
    if not shutil.which("opencode"):
        raise ValueError(tr("Не найден OpenCode. Его можно установить кнопкой на вкладке «Задача»."))
    root = RUNS / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder = root / copy_name(source)
    report(tr("Копирование исходников…"))
    count = copy_sources(source, folder)
    report(tr("{count} файлов · подготовка Git", count=count))
    # A generated AGENTS.md is part of the baseline: the agent reads it, the patch never carries it.
    if agents.strip() and not (folder / "AGENTS.md").exists():
        (folder / "AGENTS.md").write_text(agents, encoding="utf8")
    locked = (
        protected((folder / "AGENTS.md").read_text(encoding="utf8", errors="replace"))
        if (folder / "AGENTS.md").exists()
        else []
    )
    checks = project_checks(folder) if test == "project" else []
    if harness == "pi":
        (root / "harness.txt").write_text("pi", encoding="utf8")
        pi_config(root, model, url, ctx)
    if facts and mode != "read":
        import facts as collected

        (root / "facts.md").write_text(collected.collect(folder), encoding="utf8")
    if accept and mode == "dev" and test == "project":
        import rescue

        report(tr("Модель пишет приёмочные проверки по тексту задания…"))
        # A failed request leaves the job as it was without them.
        try:
            name = rescue.write_accept(folder, task)
        except (OSError, ValueError, KeyError) as e:
            name = ""
            report(tr("Приёмочные проверки не написаны: ") + str(e)[:200])
        if name:
            (root / "accept.txt").write_text(rescue.summary(folder), encoding="utf8")
    # A job without a person gets imurd-check too, when its checks can run isolated.
    # Node checks with Jest, Vite and the like cannot run isolated on Windows: then the job runs them as before.
    job_live = (
        mode == "dev"
        and test == "project"
        and any(sandbox.suits(check_args(c, root, folder), folder) for c in checks)
        and isolated(root)
    )
    live = (mode == "assist" or job_live) and freeze_checks(root, folder)
    # Outside the copy: the agent can neither read nor change it. environment() points OpenCode to it.
    (root / "opencode.json").write_text(
        json.dumps(settings(model, url, ctx, mode, test, locked, checks, web, live), ensure_ascii=False, indent=2),
        encoding="utf8",
    )
    # The task file is for the runs without a person; with one the model took it for a file of the project.
    if mode != "assist":
        (folder / "LOCALAI_JOB.md").write_text(task, encoding="utf8")
    git(folder, "init", "-q", "-b", "baseline")
    git(folder, "add", "-f", "--", ".")
    git(
        folder,
        "-c",
        "user.name=imurd AI",
        "-c",
        "user.email=local@localhost",
        "commit",
        "--no-gpg-sign",
        "-qm",
        "Baseline",
    )
    git(folder, "checkout", "-qb", "imurd")
    # OpenCode takes a project's id from .git/opencode before the first commit, which is new in every copy: one id for
    # every copy of a folder, so the sessions of earlier runs are listed again.
    (folder / ".git" / "opencode").write_text(project_id(source), encoding="utf8")
    if previous:
        # Edits of the previous run become one commit on top of the baseline: the new patch carries both runs.
        report(tr("Переношу правки прошлого запуска…"))
        changes(copy_folder(previous))
        (root / "previous.patch").write_bytes((previous / "changes.patch").read_bytes())
        try:
            git(folder, "apply", "--index", "--whitespace=nowarn", str(root / "previous.patch"))
        except ValueError as e:
            raise ValueError(
                tr("Правки прошлого запуска не накладываются: исходник изменился. Запустите без продолжения.\n")
                + str(e)
            ) from e
        git(
            folder,
            "-c",
            "user.name=imurd AI",
            "-c",
            "user.email=local@localhost",
            "commit",
            "--no-gpg-sign",
            "-qm",
            "Previous run " + previous.name,
        )
        (root / "continued.txt").write_text(previous.name, encoding="utf8")
    (root / "source.txt").write_text(str(source), encoding="utf8")
    return folder


def changes(folder):
    git(folder, "add", "-A", "--", ".")
    stats = git(folder, "diff", "--cached", "--stat", "baseline", "--", ".", *NOPATCH)
    patch = git(folder, "diff", "--cached", "--binary", "--no-ext-diff", "baseline", "--", ".", *NOPATCH)
    (folder.parent / "changes.patch").write_bytes(patch)
    (folder.parent / "changes.txt").write_bytes(stats)
    return stats.decode(errors="replace")


def snapshot(folder):
    git(folder, "add", "-A", "--", ".", *NOPATCH)
    return git(folder, "write-tree").strip()


def check_apply(root):
    """Source folder of a finished run and its patch. Refuses copies of runs and empty patches."""
    source = Path((root / "source.txt").read_text(encoding="utf8").strip())
    if not source.is_absolute() or not source.is_dir():
        raise ValueError(tr("Исходная папка не найдена: ") + str(source))
    if source.resolve().is_relative_to(RUNS.resolve()):
        raise ValueError(tr("Копии запусков не изменяются."))
    changes(copy_folder(root))
    patch = root / "changes.patch"
    if not patch.read_bytes().strip():
        raise ValueError(tr("В копии нет изменений для переноса."))
    # Checked here, not only after the run: interactive runs and failed jobs reach the apply button too.
    names = (
        git(copy_folder(root), "diff", "--cached", "--name-only", "baseline", "--", ".", *NOPATCH)
        .decode("utf8", errors="replace")
        .splitlines()
    )
    broken = matching(names, guarded(copy_folder(root)))
    if broken:
        raise ValueError(
            tr("Правки затрагивают защищённые файлы (раздел «Нельзя» AGENTS.md или сам AGENTS.md): ")
            + ", ".join(broken[:8])
            + tr(". Перенос запрещён. Если эти изменения нужны, внесите их вручную.")
        )
    return source.resolve(), patch


def patch_source(source, patch, refusal, check_only, reverse=False):
    """git apply in the source folder. All files are checked first: either the whole patch goes in or nothing changes."""
    # Paths in the patch are relative to the project folder, so git must not find a repository above it.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_CEILING_DIRECTORIES"] = str(source.parent)
    args = ["git", "-c", "core.autocrlf=false", "apply", "--whitespace=nowarn", *(["-R"] if reverse else [])]
    for extra in [["--check"]] + ([] if check_only else [[]]):
        p = subprocess.run(
            args + extra + [str(patch)], cwd=source, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60
        )
        if p.returncode:
            raise ValueError(refusal + "\n" + p.stderr.decode(errors="replace")[-600:])


def apply_patch(root, check_only=False):
    source, patch = check_apply(root)
    # changes.patch follows later edits of the copy; undo needs exactly what went into the source.
    if not check_only:
        (root / "applied.patch").write_bytes(patch.read_bytes())
    patch_source(
        source,
        patch,
        tr("Правки не переносятся: исходник изменился после копирования или файлы уже существуют."),
        check_only,
    )
    if not check_only:
        (root / "applied.txt").write_text(
            datetime.now().isoformat(timespec="seconds") + "\n" + str(source), encoding="utf8"
        )
        # The copy goes on with its conversation: what reached the source is its new starting point, so the next
        # patch holds only the later edits.
        folder = copy_folder(root)
        git(
            folder,
            "-c",
            "user.name=imurd AI",
            "-c",
            "user.email=local@localhost",
            "commit",
            "--no-gpg-sign",
            "--allow-empty",
            "-qm",
            "Applied",
        )
        git(folder, "branch", "-f", "baseline", "HEAD")
    return source, (root / "changes.txt").read_text(encoding="utf8", errors="replace")


HARNESSES = {"opencode": "OpenCode", "pi": tr("pi (экспериментально)")}
# The smallest window a job can run in. OpenCode's own prompt and tools take about 9K tokens: in a 16K window it
# compacts the history at once, and a small model returns an empty summary that ends the run (seen on a 4B model).
MIN_CTX = {"opencode": 24576, "pi": 12288}
PI = BASE / "harness" / "pi" / "node_modules" / ".bin" / ("pi.cmd" if os.name == "nt" else "pi")
GUARD = BASE / "harness" / "guard.ts"
PROMPT = (
    " Do not ask clarifying questions: nobody can answer them in this run. If something is unclear, "
    "choose a reasonable option, state it and continue. Reply in Russian."
)


def harness_of(root):
    try:
        return (root / "harness.txt").read_text(encoding="utf8").strip() or "opencode"
    except OSError:
        return "opencode"


def pi_config(root, model, url, ctx):
    """An agent folder of its own for pi: only our model, no user settings, extensions, skills or sessions."""
    agent = root / "pi-agent"
    agent.mkdir(exist_ok=True)
    (agent / "models.json").write_text(
        json.dumps(
            {
                "providers": {
                    "localllm": {
                        "baseUrl": url + "/v1",
                        "api": "openai-completions",
                        "apiKey": "local",
                        "models": [
                            {"id": model, "name": model, "contextWindow": ctx, "maxTokens": min(16384, ctx // 4)}
                        ],
                    }
                }
            },
            indent=1,
        ),
        encoding="utf8",
    )
    return agent


def pi_command(root, mode, allowed):
    if not PI.is_file():
        raise ValueError(tr("pi не установлен: npm install --prefix harness/pi @earendil-works/pi-coding-agent@1.8.0"))
    goal = (
        "Analyze the project and answer. Do not modify files."
        if mode == "read"
        else "Complete the task by creating or editing files in this folder, not just describing the changes."
    )
    model = json.loads((root / "pi-agent" / "models.json").read_text(encoding="utf8"))["providers"]["localllm"][
        "models"
    ][0]["id"]
    tools = "read,grep,find,ls" if mode == "read" else "read,edit,write,grep,find,ls" + (",bash" if allowed else "")
    # -ne/-ns/-np/--no-mcp/-na: nothing from the user's or the project's pi setup; -e loads only the guard.
    args = [
        "--print",
        "--no-session",
        "--offline",
        "--agent-dir",
        str(root / "pi-agent"),
        "-ne",
        "-e",
        str(GUARD),
        "--no-mcp",
        "-ns",
        "-np",
        "--no-themes",
        "-na",
        "--tools",
        tools,
        "--provider",
        "localllm",
        "--model",
        model,
        JOB_START + " and AGENTS.md if present. " + goal + PROMPT,
    ]
    return ["cmd.exe", "/d", "/c", "call", str(PI), *args] if os.name == "nt" else [str(PI), *args]


def command(interactive=False, mode="dev", session=None):
    binary = shutil.which("opencode")
    if not binary:
        raise ValueError(tr("Не найден opencode"))
    goal = (
        "Analyze the project and answer. Do not modify files."
        if mode == "read"
        else "Complete the task by creating or editing files in this folder, not just describing the changes."
    )
    # OpenCode 2 otherwise talks to its background service, which works in its own folder with the global
    # config: the copy, opencode.json and its permissions would not apply. A fixed title skips a model request.
    args = (
        ["--standalone", *(["--session", session] if session else [])]
        if interactive
        else [
            "run",
            "--standalone",
            "--title",
            "imurd AI job",
            JOB_START + " and AGENTS.md if present. " + goal + PROMPT,
        ]
    )
    if os.name == "nt" and binary.lower().endswith((".cmd", ".bat")):
        return ["cmd.exe", "/d", "/c", "call", binary, *args]
    return [binary, *args]


def stop_tree(proc):
    try:
        root = psutil.Process(proc.pid)
        kids = root.children(recursive=True)
        for p in kids + [root]:
            try:
                p.terminate()
            except psutil.Error:
                pass
        for p in psutil.wait_procs(kids + [root], timeout=2)[1]:
            try:
                p.kill()
            except psutil.Error:
                pass
    except psutil.Error:
        pass


# Rules of imurd for the model, as OpenCode's global AGENTS.md in the home of the run: outside the copy, so they are
# neither a file of the project nor in the patch, and the agent cannot change them. The project's own AGENTS.md is read
# as well. Written after a session where the model answered in mixed languages, left scratch scripts in the copy and
# took the 36 GB of files of a model for its memory use.
NOTES = """# imurd AI

- Answer in the language the person writes in. Do not mix words of other languages into the answer.
- The project folder is a copy: imurd offers its changes to the person afterwards. Put scratch and diagnostic scripts
  in the system temporary folder, not in the project, unless the person asks for a file in the project.
- The sizes of model files on disk are not their memory use: a MoE model keeps only part of its weights in memory, and
  a large extra .gguf part can be an n-gram table read from the disk on demand. For the real numbers read the newest
  llama-server log in {logs} (lines with "model buffer", "load-mode", "moe-cache").
"""


LIVE_NOTE = """- To run the project's checks (tests, linters), run the command `imurd-check` with no arguments. imurd runs them
  without network and personal files, and the person is not asked. Other commands that run tests need their permission.
"""

# The checks of an interactive session, run by the agent itself through one command. Only isolated: the code they run
# was written by the model. The list is fixed when the copy is made, from the person's folder and outside the copy, so
# the agent can change the code the checks test but not which commands run.
LIVE = "imurd-check"
LIVE_FILE = "live-checks.json"

RM_NOTE = """- To delete files of the project, write their paths relative to the project folder, one per line, into the file
  `.imurd-delete`, then run the command `imurd-rm` with no arguments. Other ways to delete files are refused.
"""

# Deleting files: OpenCode's rule for a command with arguments (imurd-rm *) also passes a redirect of its output into
# any file outside the copy, so the names come in a file of the copy and the rule allows the bare command only.
RM = "imurd-rm"
RM_LIST = ".imurd-delete"

RUN_NOTE = """- To run any other command (python -c "...", a script of the project, node), write it into the file `.imurd-run`,
  one command per line, at most 5, then run the command `imurd-run` with no arguments. imurd runs them in the copy
  without network and personal files, up to 2 minutes each, and prints their output. Other commands are refused.
"""

# Commands the model writes itself: python -c, a script of the project, node. They run like the checks, isolated or not
# at all; the lines come in a file of the copy for the same reason as with imurd-rm.
RUN = "imurd-run"
RUN_LIST = ".imurd-run"
RUN_MAX = 5
RUN_SECONDS = 120


def run_listed(root):
    """imurd-run: runs the commands listed in .imurd-run of the copy in the sandbox, then deletes the list. Prints their
    output; returns the first non-zero code, 3 where the sandbox is not available."""
    root = Path(root)
    folder = copy_folder(root)
    listing = folder / RUN_LIST
    if not listing.is_file() or listing.is_symlink():
        print(tr("Нет списка {name}: впишите в него команды, по одной в строке.", name=RUN_LIST))
        return 2
    commands = [c.strip() for c in listing.read_text(encoding="utf8", errors="replace").splitlines()]
    commands = [c for c in commands if c and not c.startswith("#")]
    listing.unlink()
    if not commands:
        print(tr("Список {name} пуст.", name=RUN_LIST))
        return 2
    out, code = [], 0
    try:
        if not isolated(root):
            print(tr("Песочница здесь недоступна, поэтому команды не запущены."))
            return 3
        for i, command in enumerate(commands, 1):
            if i > RUN_MAX:
                out.append(f"$ {command}\n" + tr("Не запущена: не больше {n} команд за раз.", n=RUN_MAX))
                code = code or 2
                continue
            args = check_args(command, root, folder)
            if not sandbox.suits(args, folder):
                out.append(f"$ {command}\n{SKIPPED}")
                code = code or 3
                continue
            try:
                rc, text = execute(
                    args, folder, root / f"run{i}.log", threading.Event(), lambda m: None, RUN_SECONDS, isolate=True
                )
            except InterruptedError as e:
                rc, text = 1, str(e)
            out.append(f"$ {command}\n{text.rstrip()}\n" + tr("(код {code})", code=rc))
            code = code or rc
    finally:
        sandbox.release(root)
    print("\n\n".join(out).replace("\r\n", "\n"))
    return code


def remove_listed(root):
    """imurd-rm: deletes the files listed in .imurd-delete of the copy, then the list. Only files inside the copy, not
    .git, AGENTS.md, the OpenCode config or the protected paths. Prints what it did, returns 0 when all were deleted."""
    folder = copy_folder(Path(root))
    listing = folder / RM_LIST
    if not listing.is_file() or listing.is_symlink():
        print(tr("Нет списка {name}: впишите в него файлы для удаления, по одному в строке.", name=RM_LIST))
        return 2
    names = [
        n.strip().strip('"').replace("\\", "/").removeprefix("./")
        for n in listing.read_text(encoding="utf8", errors="replace").splitlines()
    ]
    names = [n for n in names if n and not n.startswith("#")]
    listing.unlink()
    try:
        locked = guarded(folder)
    except (OSError, ValueError):
        locked = list(GUARDED)
    base, code = folder.resolve(), 0
    for name in names:
        path = Path(name)
        target = (folder / path).resolve()
        why = None
        if path.is_absolute() or path.drive or ".." in path.parts:
            why = tr("путь вне проекта")
        elif not target.is_relative_to(base) or target == base:
            why = tr("путь вне проекта")
        elif path.parts[0] == ".git" or matching([path.as_posix()], [*locked, "LOCALAI_JOB.md"]):
            why = tr("защищённый файл")
        elif not target.is_file():
            why = tr("нет такого файла")
        if why:
            print(tr("Не удалён {name}: {why}", name=name, why=why))
            code = 1
            continue
        target.unlink()
        print(tr("Удалён {name}", name=name))
    return code


def freeze_checks(root, folder):
    """Writes the checks of folder for imurd-check; True when there are any."""
    checks = project_checks(folder)
    (root / LIVE_FILE).write_text(json.dumps(checks, ensure_ascii=False), encoding="utf8")
    return bool(checks)


def frozen_checks(root):
    try:
        checks = json.loads((root / LIVE_FILE).read_text(encoding="utf8"))
    except (OSError, ValueError):
        return []
    return [c for c in checks if isinstance(c, str)] if isinstance(checks, list) else []


def live_command(root):
    """The folder with imurd-check for PATH: a .cmd for cmd and PowerShell, a script for sh and Git Bash. Python of the
    program with -E and the script's own path: neither PYTHONPATH nor a work.py of the copy can replace the code."""
    bin_dir = root / "bin"
    bin_dir.mkdir(exist_ok=True)
    python, script = Path(sys.executable), BASE / "imurd_check.py"
    for name, extra in [(LIVE, ""), (RM, " --rm"), (RUN, " --run")]:
        (bin_dir / (name + ".cmd")).write_bytes(
            f'@"{python}" -B -E -X utf8 "{script}"{extra} "{root}"\r\n'.encode("utf8")
        )
        (bin_dir / name).write_bytes(
            f'#!/bin/sh\nexec "{python.as_posix()}" -B -E -X utf8 "{script.as_posix()}"{extra} "{root.as_posix()}"\n'.encode(
                "utf8"
            )
        )
        if os.name != "nt":
            (bin_dir / name).chmod(0o755)
    return bin_dir


def may_remove(root, command=RM):
    """Whether the OpenCode config of the run allows command: imurd-rm (not in the read-only mode), imurd-run."""
    try:
        rules = json.loads((root / "opencode.json").read_text(encoding="utf8")).get("permissions", [])
    except (OSError, ValueError):
        return False
    return any(r.get("resource") == command and r.get("effect") == "allow" for r in rules)


def core_cfg():
    import core

    return core.CFG


def environment(folder):
    env = os.environ.copy()
    for k in [k for k in env if k.startswith(("OPENCODE_", "LAB_"))]:
        env.pop(k, None)
    # OpenCode otherwise merges the user's global config, AGENTS.md and skills from ~/.config/opencode, ~/.claude and
    # ~/.agents into every run: other models, plugins, MCP servers and instructions. An empty home of the run replaces
    # them; the project folder (the copy) still supplies its AGENTS.md.
    home = folder.parent / "opencode-home"
    (home / "opencode").mkdir(parents=True, exist_ok=True)
    logs = Path(os.environ.get("IMURD_HOME") or BASE) / "logs"
    live = frozen_checks(folder.parent)
    remove = may_remove(folder.parent)
    (home / "opencode" / "AGENTS.md").write_text(
        NOTES.format(logs=logs)
        + (LIVE_NOTE if live else "")
        + (RUN_NOTE if live and may_remove(folder.parent, RUN) else "")
        + (RM_NOTE if remove else ""),
        encoding="utf8",
    )
    # Sessions go to the history of the project, not to ~/.local/share/opencode with the person's own sessions.
    data = history(folder.parent) or home
    data.mkdir(parents=True, exist_ok=True)
    # OpenCode takes its project folder from PWD when set (Git Bash, MSYS). It must be the copy, not the caller's folder.
    env.update(
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUTF8="1",
        PWD=str(folder),
        OPENCODE_CONFIG=str(folder.parent / "opencode.json"),
        XDG_CONFIG_HOME=str(home),
        XDG_DATA_HOME=str(data),
        XDG_STATE_HOME=str(data),
        OPENCODE_TEST_HOME=str(home),
        OPENCODE_DISABLE_AUTOUPDATE="1",
    )
    # OpenCode's search reads the person's Exa key from here; without one it calls Exa without a key, with its limit.
    exa_key = str(core_cfg().get("exa_key") or "").strip()
    if exa_key:
        env["EXA_API_KEY"] = exa_key
    if live or remove:
        bin_dir = live_command(folder.parent)
        env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
    return env


# A small model can repeat one refused command for half an hour. Normal runs repeat an action up to 3 times in a row.
LOOP = 8
LOOP_NOTE = tr("Агент остановлен: повторял одно и то же действие.")
LOOP_ADVICE = tr(" Не повторяй запрещённую команду: ответ не изменится, проверки запустит программа.")

# An answer cut at the token limit (pi) or a history that could not be compacted (OpenCode): the files written so far are
# kept, and the next attempt continues from them in an empty window.
CUT = re.compile(r"reached (?:its|the) output token limit")
CONTINUE = tr(
    "\n\nПрошлая попытка прервана: не хватило места на ответ. Сделанное сохранено. Посмотри, какие файлы уже есть, "
    "и сделай только недостающее. Создавай по одному файлу за ответ, без длинных рассуждений."
)


class Repeats:
    """Finds the same tool call LOOP times in a row in the growing log of OpenCode. Edits do not count: the log names
    only the file, and several edits of one file are normal work."""

    CALL = re.compile(r"^[⚙→✗✱$%] ?.+")

    def __init__(self, log):
        self.log, self.offset, self.rest, self.last, self.count = log, 0, b"", None, 0

    def found(self):
        with self.log.open("rb") as f:
            f.seek(self.offset)
            data = f.read()
        self.offset += len(data)
        *lines, self.rest = (self.rest + data).split(b"\n")
        for line in lines:
            line = re.sub(r"\x1b\[[0-9;]*m", "", line.decode("utf8", errors="replace")).strip()
            if line.startswith("←"):
                self.last, self.count = None, 0
            elif self.CALL.match(line):
                self.count = self.count + 1 if line == self.last else 1
                self.last = line
                if self.count >= LOOP:
                    return True
        return False


def isolated(root):
    """Whether checks of this job run without network and personal files: settings.json "isolation" (on by default)
    and a system that allows it. The answer is kept in the job's status for the person to see."""
    import core

    if not core.CFG.get("isolation", True) or not sandbox.available():
        return False
    return probe(root)[0]


_probed = {}


def probe(root):
    """Starts the job's Python isolated once per Python: a system may allow the container and still not let it run
    (other rights on the Python folder, an admin account). Then checks run as before and the job says so."""
    python = project_python(root)
    if python not in _probed:
        import shutil

        folder = root / "sandbox-probe"
        folder.mkdir(parents=True, exist_ok=True)
        try:
            code, text = execute_isolated(
                [python, "-c", "print('imurd-ok')"],
                folder,
                root / "sandbox-probe.log",
                threading.Event(),
                lambda m: None,
                60,
            )
            _probed[python] = ("imurd-ok" in text, text.strip()[-300:] or tr("код {code}", code=code))
        except (OSError, InterruptedError, sandbox.Unavailable) as e:
            _probed[python] = (False, str(e)[-300:])
        finally:
            shutil.rmtree(folder, ignore_errors=True)
            sandbox.forget(root, folder)
    return _probed[python]


def execute_isolated(args, folder, log, abort, report, timeout):
    root = folder.parent
    proc = sandbox.start(args, folder, log, dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1"), root, folder)
    start = time.monotonic()
    while proc.poll() is None:
        if abort.wait(0.25) or time.monotonic() - start > timeout:
            proc.kill()
            raise InterruptedError(tr("Остановлено или превышен тайм-аут"))
    try:
        text = log.read_bytes()[-4500:].decode(errors="replace")
    except OSError:
        text = ""
    return proc.returncode, text


def execute(args, folder, log, abort, report, timeout=1800, extra=None, repeats=False, isolate=False):
    if isolate:
        return execute_isolated(args, folder, log, abort, report, timeout)
    env = dict(environment(folder), **(extra or {}))
    with log.open("wb") as out:
        proc = subprocess.Popen(
            args,
            cwd=folder,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            **children.options(),
        )
        children.bind(proc)
        start = time.monotonic()
        last = 0
        watch = Repeats(log) if repeats else None
        while proc.poll() is None:
            if abort.wait(0.25) or time.monotonic() - start > timeout:
                stop_tree(proc)
                raise InterruptedError(tr("Остановлено или превышен тайм-аут"))
            if log.stat().st_size != last:
                last = log.stat().st_size
                report(tr("{stem} · журнал {last} байт", stem=log.stem, last=last))
                if watch and watch.found():
                    stop_tree(proc)
                    out.seek(0, 2)
                    out.write(("\n" + LOOP_NOTE + "\n").encode("utf8"))
                    out.flush()
                    return 0, log.read_bytes()[-4500:].decode(errors="replace")
    return proc.returncode, log.read_bytes()[-4500:].decode(errors="replace")


def run_job(folder, task, idx, mode, test, abort, report, stats=None, only=(), tries=3, stop=None):
    """stats, when given, receives the number of attempts, whether the tests passed (missing: not run) and the output
    of the last failed check. only: the project checks to run, when not all of them. stop: called before each attempt
    with the output of the checks the attempt before failed (None after any other outcome); a text it returns ends
    the job with that text and stats['halt'] (rescue.ladder keeps its budget and its loop guard so)."""
    stats = {} if stats is None else stats
    if mode == "read":
        test = "no"
    elif mode == "docker":
        test = "docker"
    if test == "docker" and not shutil.which("docker"):
        raise ValueError(tr("Не найден Docker"))
    if test == "docker" and dependencies(folder):
        raise ValueError(
            tr(
                "Проверка в Docker работает только для Python-проектов без внешних зависимостей: у контейнера нет сети, "
                "зависимости из "
            )
            + dependencies(folder)
            + tr(" не установить. Выберите «На компьютере · unittest/pytest».")
        )
    root = folder.parent
    (root / f"{idx}-task.md").write_text(task, encoding="utf8")
    before = snapshot(folder)
    locked = guarded(folder)
    checks = project_checks(folder, baseline_agents(folder)) if test == "project" else []
    checks = [c for c in checks if c in only] or checks
    if test == "project" and (folder / ACCEPT_PY).is_file() and ACCEPT_CHECK not in checks:
        checks.append(ACCEPT_CHECK)
    if any(c.startswith(NODE) for c in checks) and not link_modules_possible(root):
        raise ValueError(
            tr("Для проверок ")
            + ", ".join(c for c in checks if c.startswith(NODE))
            + tr(
                " в исходном проекте нужны установленные пакеты: "
                "выполните там npm install (или pnpm/yarn) и запустите задание снова."
            )
        )
    allowed = test_commands(mode, test, checks)
    if allowed and frozen_checks(root) and test == "project":
        # The checks of this run, accept.py included, isolated through imurd-check (prepare chose it).
        (root / LIVE_FILE).write_text(json.dumps(checks, ensure_ascii=False), encoding="utf8")
        allowed = [LIVE]
    if checks:
        task += tr("\n\nПосле правок программа выполнит проверки: ") + "; ".join(checks) + "."
    if allowed == [LIVE]:
        task += tr("\n\nТесты запускай сам командой imurd-check без аргументов: она выполняет эти проверки.")
    elif allowed:
        task += (
            tr("\n\nТесты можно запускать самостоятельно: ")
            + ", ".join(c.rstrip("*") for c in allowed[:3])
            + tr(". Другие команды запрещены.")
        )
    # Facts collected by prepare() follow the task, which stays word for word at the top.
    if (root / "facts.md").is_file():
        task += "\n\n---\n" + (root / "facts.md").read_text(encoding="utf8")
    message = task
    agent = HARNESSES[harness_of(root)].split()[0]
    safe = test in LOCAL_TESTS and isolated(root)
    if test in LOCAL_TESTS:
        stats["isolated"] = safe
    failed = None
    for attempt in range(1, tries + 1):
        if abort.is_set():
            raise InterruptedError(tr("Остановлено"))
        halt = stop(failed) if stop else ""
        if halt:
            stats["halt"] = halt
            raise ValueError(halt)
        failed = None
        stats["attempts"] = attempt
        job = folder / "LOCALAI_JOB.md"
        if job.is_symlink():
            raise ValueError(tr("Неожиданная ссылка на задание"))
        job.write_text(message, encoding="utf8")
        report(tr("Задача {idx} · попытка {attempt}/{tries} · ", idx=idx, attempt=attempt, tries=tries) + agent)
        if harness_of(root) == "pi":
            # The guard of pi gets the same rules as opencode.json: protected paths and the allowed commands.
            rules = dict(
                IMURD_LANG=i18n.LANG,
                IMURD_LOCKED=json.dumps([*locked, "LOCALAI_JOB.md", ".git/"]),
                IMURD_ALLOWED=json.dumps(allowed),
                IMURD_LOOP=str(LOOP),
                IMURD_LOOP_NOTE=LOOP_NOTE,
            )
            code, answer = execute(
                pi_command(root, mode, allowed), folder, root / f"{idx}-{attempt}-agent.log", abort, report, extra=rules
            )
        else:
            code, answer = execute(
                command(mode=mode), folder, root / f"{idx}-{attempt}-agent.log", abort, report, repeats=True
            )
        # An aborted pi exits with an error code.
        looped = LOOP_NOTE in answer
        cut = bool(code and CUT.search(answer))
        if code and not looped and not cut:
            raise ValueError(tr("{agent} завершился с кодом {code} · ", agent=agent, code=code) + answer[-400:])
        written = config_written(folder)
        if written:
            raise ValueError(
                tr("Агент создал файлы настроек OpenCode: ")
                + ", ".join(written)
                + tr(". Задание остановлено, перенос этих файлов невозможен.")
            )
        broken = touched_protected(folder, locked)
        if broken:
            raise ValueError(tr("Агент изменил файлы из раздела «Нельзя» AGENTS.md: ") + ", ".join(broken[:8]))
        if looped and mode == "read":
            raise ValueError(LOOP_NOTE + tr(" Ответа нет."))
        if cut and attempt < tries:
            message = task + CONTINUE
            continue
        silent = not answer.strip()
        unchanged = snapshot(folder) == before
        # A small model may finish the edits and end its turn without a word: then the checks judge the edits.
        if cut and (mode == "read" or unchanged):
            raise ValueError(
                tr("Модели не хватает места на ответ. Разбейте задание на части или выберите профиль с большим окном.")
            )
        if silent and (mode == "read" or unchanged):
            raise ValueError(tr("{agent} завершился без ответа. Проверьте журнал задания.", agent=agent))
        if mode != "read" and unchanged:
            # A small model may give the code in its answer instead of writing it: once more, with a reminder.
            if attempt == 1 and not looped:
                message = task + NOWRITE
                continue
            return NOCHANGE + (" · " + LOOP_NOTE if looped else tr(" · проверьте ответ агента"))
        if test == "no":
            return (
                LOOP_NOTE + tr(" Правки есть")
                if looped
                else tr("Ответ обрезан, правки есть")
                if cut
                else tr("{agent} внёс правки, но не дал ответа", agent=agent)
                if silent
                else tr("Ответ получен")
            ) + tr(" · тесты выключены")
        if test == "project" and not checks and not previewable(root):
            return tr(
                "Проверок в проекте не найдено · правки не проверены. Их можно задать разделом «Проверка» в AGENTS.md"
            )
        report(tr("Задача {idx} · проверка {test}", idx=idx, test=test))
        if test == "project":
            code, output = run_checks(checks, folder, root, f"{idx}-{attempt}", abort, report) if checks else (0, "")
            if checks and run_checks.alone:
                stats["isolated"] = False
            if not code:
                code, output = page_errors(root, report)
            if not code:
                stats["tests"] = True
                return tr("Проверки прошли · ") + "; ".join(checks or [tr("страница без ошибок консоли")])
            stats["tests"] = False
            stats["output"] = failed = output
            message = (
                task
                + tr("\n\nПоправь реализацию с учётом вывода проверок. Не изменяй проверки и их настройки.")
                + (LOOP_ADVICE if looped else "")
                + "\n"
                + output
            )
            continue
        if test == "docker":
            name = "localai-" + uuid.uuid4().hex[:10]
            args = [
                "docker",
                "run",
                "--rm",
                "--name",
                name,
                "--network",
                "none",
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--pids-limit",
                "96",
                "--memory",
                "768m",
                "--cpus",
                "2",
                "--tmpfs",
                "/tmp",
                "--mount",
                f"type=bind,source={folder.resolve()},target=/work,readonly",
                "-w",
                "/work",
                "python:3.12-slim",
                "python",
                "-B",
                "-m",
                "unittest",
                "discover",
                "-v",
            ]
        else:
            args = [project_python(root), "-B", "-m"] + (
                ["pytest", "-q", "-p", "no:cacheprovider"] if test == "pytest" else ["unittest", "discover", "-v"]
            )
        try:
            code, output = execute(
                args, folder, root / f"{idx}-{attempt}-tests.log", abort, report, 600, isolate=test != "docker" and safe
            )
        except InterruptedError:
            if test == "docker":
                subprocess.run(["docker", "stop", name], capture_output=True, timeout=20)
            raise
        if code in (125, 126, 127) and test == "docker":
            raise ValueError(tr("Ошибка Docker · ") + output[-400:])
        # Exit code 5: neither unittest nor pytest found tests. Retrying cannot fix that.
        if code == 5 or "Ran 0 tests" in output or "no tests ran" in output:
            return tr("Тестов в проекте нет · правки не проверены")
        if not code:
            stats["tests"] = True
            return tr("Тесты прошли · ") + tests_summary(output)
        stats["tests"] = False
        stats["output"] = failed = output
        message = (
            task
            + tr("\n\nПоправь реализацию с учётом вывода тестов. Не изменяй проверки.")
            + (LOOP_ADVICE if looped else "")
            + "\n"
            + output
        )
    if tries != 3:
        raise ValueError(tr("Попытки ({n}) не прошли проверки.", n=tries))
    raise ValueError(
        tr("После трёх попыток проверки не прошли. Задание остановлено, следующие задания очереди продолжатся.")
    )


def tests_summary(output):
    """A short line for a test run that passed: the count from unittest or pytest, else the last line of the output."""
    ran = re.findall(r"^Ran (\d+) tests? in", output, re.M)
    if ran:
        return tr("выполнено {ran}", ran=ran[-1])
    passed = re.findall(r"(\d+) passed", output)
    if passed:
        return tr("прошло {passed}", passed=passed[-1])
    lines = [l.strip() for l in output.splitlines() if l.strip()]
    return lines[-1][:120] if lines else tr("без вывода")


# Console messages that mean the page is broken. Chrome's log has no level, so the text decides.
HANG = tr(
    "Браузер не дождался страницы за 90 секунд: она зависает. Ищи бесконечный цикл, например while без выхода или цикл, который сам себя запускает без паузы."
)
PAGE_ERROR = re.compile(r"Uncaught|\bError\b|Failed to load|is not defined|Cannot read|404|SyntaxError", re.I)


def previewable(root):
    """A page to open and a browser to open it; an npm dev server also needs the source's packages."""
    import preview

    kind = preview.target(copy_folder(root))
    if kind is None or preview.browser() is None:
        return False
    return kind[0] == "static" or link_modules_possible(root)


def page_errors(root, report):
    """Opens a web project in the headless browser after the checks: (1, errors for the agent) or (0, '').
    Projects without a page or without a browser pass."""
    import preview

    if not previewable(root):
        return 0, ""
    try:
        result = preview.run(root, report)
    except ValueError as e:
        return 1, tr("Страница не открылась: ") + str(e)
    except subprocess.TimeoutExpired:
        return 1, HANG
    errors = [m for m in result["console"] if PAGE_ERROR.search(m)]
    if errors:
        return 1, tr("Ошибки в консоли браузера на странице ") + result["url"] + ":\n" + "\n".join(errors[:20])
    # A page that loads cleanly may still break at the first click or key: it is played with once more.
    report(tr("Проверка страницы · клик, клавиши, кнопки"))
    try:
        played = preview.exercise(copy_folder(root), preview.browser())
    except subprocess.TimeoutExpired:
        return 1, HANG
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0, ""
    errors = list(dict.fromkeys(m for m in played if PAGE_ERROR.search(m)))
    if errors:
        return 1, tr(
            "Страница открывается без ошибок, но ломается, когда на неё нажимают (клик по центру, стрелки, пробел, буквы, рисование на холсте, кнопки). Ошибки в консоли браузера:"
        ) + "\n" + "\n".join(errors[:20])
    accept = copy_folder(root) / ACCEPT_JS
    if not accept.is_file():
        return 0, ""
    report(tr("Приёмочная проверка страницы"))
    script = (
        "window.addEventListener('load',()=>setTimeout(()=>{try{\n"
        + accept.read_text(encoding="utf8", errors="replace")
        + "\n}catch(e){console.error('ACCEPT FAIL: '+e)}},0));"
    )
    try:
        checked = preview.exercise(copy_folder(root), preview.browser(), script)
    except subprocess.TimeoutExpired:
        return 1, HANG
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0, ""
    # The page itself loaded without a SyntaxError just before: one now is in the acceptance script, which the agent
    # cannot fix, so it is left out rather than failing every attempt.
    if any("SyntaxError" in m for m in checked):
        return 0, ""
    errors = list(dict.fromkeys(m for m in checked if "ACCEPT FAIL" in m or PAGE_ERROR.search(m)))
    if not errors:
        return 0, ""
    return 1, tr(
        "Страница не выполняет требования задания: так говорит приёмочная проверка {name}, написанная до начала работы. Её менять нельзя. Что не так:",
        name=ACCEPT_JS,
    ) + "\n" + "\n".join(errors[:20])


def baseline_agents(folder):
    try:
        return git(folder, "show", "baseline:AGENTS.md").decode("utf8", errors="replace")
    except ValueError:
        return ""


def link_modules_possible(root):
    """npm can run: the source has its packages installed, or package.json declares none."""
    try:
        source = Path((root / "source.txt").read_text(encoding="utf8").strip())
    except OSError:
        return False
    if (source / "node_modules").is_dir():
        return True
    try:
        package = json.loads((copy_folder(root) / "package.json").read_text(encoding="utf8"))
    except (OSError, ValueError):
        return False
    return not (package.get("dependencies") or package.get("devDependencies"))


def run_checks(checks, folder, root, name, abort, report, only_isolated=False):
    """Runs the checks in order and stops at the first failure: (exit code, output for the agent).
    only_isolated: a check that cannot run isolated is skipped with a note instead of running as before."""
    modules = attach_modules(folder, root, report, abort) if any(c.startswith(NODE) for c in checks) else None
    if modules:
        # The packages must never reach git status or a patch.
        exclude = folder / ".git" / "info" / "exclude"
        exclude.parent.mkdir(exist_ok=True)
        if "/node_modules" not in (exclude.read_text(encoding="utf8") if exclude.exists() else ""):
            with exclude.open("a", encoding="utf8") as f:
                f.write("\n/node_modules\n")
    outputs = []
    # Checks that ran without isolation; run_job reports them.
    alone = run_checks.alone = []
    try:
        for i, check in enumerate(checks, 1):
            report(tr("проверка {i}/{checks} · {check}", i=i, checks=len(checks), check=check))
            args = check_args(check, root, folder)
            safe = isolated(root) and sandbox.suits(args, folder)
            if not safe and only_isolated:
                outputs.append(f"$ {check}\n" + SKIPPED)
                continue
            if not safe:
                alone.append(check)
            code, output = execute(args, folder, root / f"{name}-check{i}.log", abort, report, 600, isolate=safe)
            # pytest without tests: nothing to verify in this step, the other checks decide.
            if code == 5 and "pytest" in check:
                code = 0
            outputs.append(f"$ {check}\n{output.strip()[-2500:]}")
            if code:
                return code, "\n\n".join(outputs)
        return 0, "\n\n".join(outputs)
    finally:
        packages.detach(modules)


SKIPPED = tr("Пропущена: на этой системе эта проверка не работает в песочнице. Её запустит человек.")


def live_check(root):
    """imurd-check: the frozen checks of the session, isolated or not at all. Prints their output, returns the code."""
    root = Path(root)
    checks = frozen_checks(root)
    if not checks:
        print(tr("У проекта нет проверок: их задаёт раздел «Проверка» в AGENTS.md."))
        return 2
    try:
        if not isolated(root):
            print(
                tr("Песочница здесь недоступна, поэтому проверки не запущены. Команды проверок: ")
                + "; ".join(checks)
                + tr(". Запустить их напрямую можно только с разрешения человека.")
            )
            return 3
        folder = copy_folder(root)
        if not any(sandbox.suits(check_args(c, root, folder), folder) for c in checks):
            print("\n".join(f"$ {c}\n{SKIPPED}" for c in checks))
            return 3
        try:
            code, output = run_checks(checks, folder, root, "live", threading.Event(), lambda m: None, True)
        except InterruptedError as e:
            code, output = 1, str(e)
    finally:
        # The probe and the checks gave the container access to the copy: taken back after each run.
        sandbox.release(root)
    print(output.replace("\r\n", "\n"))
    print(tr("Проверки прошли.") if code == 0 else tr("Проверка не прошла, код {code}.", code=code))
    return code


def run_steps(folder, task, steps, mode, test, abort, report, stats=None):
    """Runs a planned task step by step in the same copy. Each step has its own attempts and checks; a failed step
    stops the rest. The agent sees the whole plan but works on one step. A step that names some of the project's checks
    in backticks is judged by them alone; only checks of AGENTS.md count, since the model may have written the plan."""
    stats = {} if stats is None else stats
    plan = "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
    results = []
    stats.update(steps=len(steps), attempts=0)
    checks = project_checks(folder, baseline_agents(folder)) if test == "project" else []
    for i, step in enumerate(steps, 1):
        report(tr("Шаг {i}/{steps} · {step}", i=i, steps=len(steps), step=step[:80]))
        message = tr(
            "Общая задача:\n{task}\n\nПлан:\n{plan}\n\nСейчас выполни только шаг {i} из {steps}: {step}\n"
            "Предыдущие шаги уже выполнены, их изменения есть в коде. Следующие шаги не делай.",
            task=task,
            plan=plan,
            i=i,
            steps=len(steps),
            step=step,
        )
        one = {}
        try:
            result = run_job(
                folder, message, i, mode, test, abort, report, one, [c for c in checks if f"`{c}`" in step]
            )
        except ValueError as e:
            stats["attempts"] += one.get("attempts", 0)
            if "isolated" in one:
                stats["isolated"] = one["isolated"]
            if "tests" in one:
                stats["tests"] = False
            stats["done_steps"] = i - 1
            raise ValueError(tr("Шаг {i} из {steps} не выполнен: {e}", i=i, steps=len(steps), e=e)) from e
        stats["attempts"] += one.get("attempts", 0)
        if "tests" in one:
            stats["tests"] = stats.get("tests", True) and one["tests"]
        results.append(f"{i}. {result}")
    stats["done_steps"] = len(steps)
    if all(r.split(". ", 1)[1].startswith(NOCHANGE) for r in results):
        return NOCHANGE + tr(" ни на одном шаге · проверьте ответ агента")
    return tr("Выполнено шагов: {steps}\n", steps=len(steps)) + "\n".join(results)


def dependencies(folder):
    """File that lists third-party packages of the project, or ''."""
    req = folder / "requirements.txt"
    if req.is_file() and any(
        l.strip() and not l.strip().startswith("#")
        for l in req.read_text(encoding="utf8", errors="replace").splitlines()
    ):
        return "requirements.txt"
    for name in ("package.json", "Pipfile", "poetry.lock"):
        if (folder / name).is_file():
            return name
    py = folder / "pyproject.toml"
    if py.is_file() and re.search(
        r'^\s*dependencies\s*=\s*\[\s*["\']', py.read_text(encoding="utf8", errors="replace"), re.M
    ):
        return "pyproject.toml"
    return ""
