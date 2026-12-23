"""Jobs of any project: one queue, one runner, the status of each job in its run folder (status.json).
One job runs at a time: jobs share one model and one KV cache, interleaved requests would evict each other."""

from i18n import tr
import asyncio
import json
import re
import subprocess
import threading
import time
import webbrowser
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from textual.widgets import Static, Button, DataTable, RichLog, Collapsible
from textual.containers import Vertical, Horizontal
import core
import lab
import work
import rescue
import taskstats
import desktop
import projects
import preview
import brief
import facts
import packages
import outcome
import system
import hardware
import sandbox

STATES = {
    "queued": tr("в очереди"),
    "preparing": tr("подготовка"),
    "running": tr("работает"),
    "testing": tr("проверка"),
    "done": tr("готово"),
    "nochange": tr("без правок"),
    "failed": tr("ошибка"),
    "stopped": tr("остановлено"),
    "interactive": tr("в окне OpenCode"),
    "unknown": "—",
}
ACTIVE = ("queued", "preparing", "running", "testing")
# Actions that stop or restart the model server and would break a running job.
SERVER_KEYS = {
    "appupgrade",
    "start",
    "restart",
    "stop",
    "applyprofile",
    "bench",
    "tune",
    "series",
    "experiment",
    "quick",
    "engine",
    "update",
    "setup",
    "external",
}


def tokens(log, offset):
    """Prompt and generated tokens the server reported after offset in its log."""
    try:
        with open(log, "rb") as f:
            f.seek(offset)
            text = f.read().decode(errors="replace")
    except (OSError, TypeError):
        return None, None
    count = lambda kind: sum(int(n) for n in re.findall(kind + r" time =\s*[\d.]+ ms /\s*(\d+) tokens", text))
    return count("prompt eval"), count(r"\|\s+eval")


def write_status(root, **fields):
    path = root / "status.json"
    data = read_status(root)
    data.update(fields)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf8")
    tmp.replace(path)


def read_status(root):
    try:
        return json.loads((root / "status.json").read_text(encoding="utf8"))
    except (OSError, ValueError):
        return {}


def describe_run(root):
    """Status of a run folder; runs made before 2.8 have no status.json and are described from their files."""
    s = read_status(root)
    if "state" not in s:
        task = root / "1-task.md"
        s = (
            dict(
                state="done" if (root / "changes.txt").exists() else "unknown",
                task=task.read_text(encoding="utf8", errors="replace").strip() if task.exists() else "",
                source=(root / "source.txt").read_text(encoding="utf8").strip()
                if (root / "source.txt").exists()
                else "",
            )
            | s
        )
    if (root / "applied.txt").exists():
        s["applied"] = True
    return s


@dataclass
class Job:
    source: Path
    task: str
    mode: str
    test: str
    agents: str = ""
    cont: bool = False
    steps: bool = False
    # Facts collected by code follow the task (facts.py). On by default: 13/15 against 10/15 without them and
    # 18 % fewer tokens per solved task (bench/brief_ab.py --variants AC). settings.json "facts": false turns them off.
    facts: bool = field(default_factory=lambda: bool(core.CFG.get("facts", True)))
    # 'opencode' or the experimental 'pi' (settings.json 'harness'); see bench/harness_ab.py.
    harness: str = field(
        default_factory=lambda: (
            core.CFG.get("harness", "opencode") if core.CFG.get("harness") in work.HARNESSES else "opencode"
        )
    )
    # Acceptance checks before the code and the analysis of a failure (rescue.py): settings.json "accept" and "rescue";
    # off until measured on the bench (bench/harness_ab.py --accept --rescue).
    accept: bool = field(default_factory=lambda: bool(core.CFG.get("accept", False)))
    rescue: bool = field(default_factory=lambda: bool(core.CFG.get("rescue", False)))
    # The ladder after a failure (rescue.ladder: retry, clean copy, analysis and steps, the other agent) under one
    # budget; settings.json "ladder", off until measured (bench/harness_ab.py --ladder). It includes the analysis.
    ladder: bool = field(default_factory=lambda: bool(core.CFG.get("ladder", False)))
    key: str = field(default_factory=lambda: "q" + datetime.now().strftime("%H%M%S%f"))
    root: Path | None = None
    abort: threading.Event = field(default_factory=threading.Event)


def view():
    with Vertical(id="jobsbox"):
        yield Static(tr("Задания"), classes="heading")
        yield Static(
            tr(
                "Задания выполняются по одному в порядке очереди: у них одна модель. Пока они идут, можно готовить следующие и пользоваться чатом."
            ),
            classes="dim",
        )
        yield DataTable(id="jobtable", cursor_type="row", zebra_stripes=True)
        yield Static(id="jobinfo", markup=False)
        with Horizontal():
            yield Button(tr("Открыть копию"), id="jobdir")
            yield Button(tr("Посмотреть правки"), id="diffjob")
            yield Button(tr("Предпросмотр"), id="previewjob")
            yield Button(tr("Перенести в проект…"), id="applyjob")
            yield Button(tr("Отменить перенос…"), id="undojob")
            yield Button(tr("Убрать из списка"), id="hidejob")
            yield Button(tr("Остановить"), id="killjob", variant="error")
        with Vertical(id="applyconfirm"):
            yield Static(id="applywarning", markup=False)
            with Horizontal():
                yield Button(tr("Отмена"), id="cancelapply")
                yield Button(tr("Перенести правки"), id="confirmapply", variant="error")
        with Collapsible(title=tr("Подробности для специалиста · журнал агента"), id="jobdetails"):
            yield Static(
                tr(
                    "Что агент читал, менял и в чём ему отказали. Строки с ✗ и Error часто безобидны: агент пробует иначе. Итог смотрите выше."
                ),
                classes="dim",
            )
            yield RichLog(id="jobstatus", wrap=True, max_lines=300)
            yield Button(tr("Открыть журнал целиком"), id="joblog")
        yield Button(tr("Сообщить о проблеме…"), id="problem")


class Jobs:
    def init_jobs(self):
        self.jobq = []
        self.job = None
        self.selected_job = None
        self.job_refresh_at = 0
        self.w("jobtable").add_columns(
            tr("Начато"), tr("Проект"), tr("Задание"), tr("Состояние"), tr("Попытка"), tr("Итог")
        )
        self.w("applyconfirm").display = False
        # A job that was running when the program closed has no runner any more.
        for status in work.RUNS.glob("*/status.json"):
            s = read_status(status.parent)
            if s.get("state") in ACTIVE:
                write_status(status.parent, state="stopped", error=tr("Программа была закрыта во время задания"))
        work.prune()
        self.refresh_jobs()

    def jobs_active(self):
        return self.job is not None or bool(self.jobq)

    def job_rows(self):
        rows = []
        for j in reversed(self.jobq):
            rows.append((j.key, dict(state="queued", source=str(j.source), task=j.task)))
        if self.job and self.job.root is None:
            rows.append((self.job.key, dict(state="preparing", source=str(self.job.source), task=self.job.task)))
        shown = [
            p for p in sorted(work.RUNS.glob("*/source.txt"), reverse=True) if not (p.parent / "hidden.txt").exists()
        ]
        for status in shown[:40]:
            rows.append((status.parent.name, describe_run(status.parent)))
        return rows

    def refresh_jobs(self):
        if not self.is_running:
            return
        table = self.w("jobtable")
        keep = self.selected_job
        table.clear()
        self.job_index = {}
        for key, s in self.job_rows():
            self.job_index[key] = s
            started = key[9:11] + ":" + key[11:13] + " " + key[6:8] + "." + key[4:6] if key[:1].isdigit() else "—"
            state = STATES.get(s.get("state"), s.get("state", "—")) + (tr(" · перенесено") if s.get("applied") else "")
            table.add_row(
                started,
                Path(s.get("source", "")).name or "—",
                (s.get("task") or "").splitlines()[0][:48] if s.get("task") else "—",
                state,
                str(s.get("attempt") or "—"),
                (s.get("result") or s.get("phase") or "")[:60],
                key=key,
            )
        if keep in self.job_index:
            table.move_cursor(row=list(self.job_index).index(keep))
        self.show_job(keep if keep in self.job_index else None)

    def on_data_table_row_highlighted(self, event):
        if event.data_table.id != "jobtable" or event.row_key is None:
            return
        self.show_job(event.row_key.value)

    def show_job(self, key):
        """Buttons and details for the highlighted job. self.current is its copy, as the actions expect."""
        w = self.w
        self.selected_job = key
        s = self.job_index.get(key, {}) if key else {}
        root = work.RUNS / key if key and key[:1].isdigit() else None
        self.current = root / "project" if root and (root / "project").is_dir() else None
        state = s.get("state")
        finished = root is not None and state not in ACTIVE
        w("jobdir").display = w("diffjob").display = self.current is not None
        w("previewjob").display = self.current is not None and finished and preview.target(self.current) is not None
        w("joblog").display = root is not None and any(root.glob("*-agent.log"))
        w("applyjob").display = (
            finished
            and s.get("mode") != "read"
            and not s.get("applied")
            and state in ("done", "nochange", "failed", "stopped", "interactive", "unknown")
        )
        w("undojob").display = finished and bool(s.get("applied"))
        w("hidejob").display = finished
        w("jobdetails").display = root is not None
        w("killjob").display = state in ACTIVE
        w("killjob").label = tr("Убрать из очереди") if state == "queued" else tr("Остановить")
        if not key:
            w("jobinfo").update(tr("Заданий пока нет") if not self.job_index else tr("Выберите задание в таблице"))
            return
        lines = [
            f"{Path(s.get('source', '')).name} · {STATES.get(state, state)}"
            + (tr(" · попытка {attempt}", attempt=s["attempt"]) if s.get("attempt") else "")
        ]
        if s.get("plan"):
            lines.append(tr("План: ") + " · ".join(f"{i}) {p[:60]}" for i, p in enumerate(s["plan"], 1)))
        if s.get("accept"):
            lines.append(s["accept"][:300])
        if s.get("rungs"):
            lines.append(
                tr("Лестница: ")
                + " → ".join(rescue.RUNGS.get(r, r) for r in s["rungs"])
                + (tr(" · решено на «{name}»", name=rescue.RUNGS.get(s["rung"], s["rung"])) if s.get("rung") else "")
                + tr(" · запусков агента: {n}", n=s.get("runs") or 0)
            )
        if s.get("why"):
            lines.append(
                tr("Разбор неудачи: ")
                + s["why"]
                + " · "
                + " · ".join(f"{i}) {p[:60]}" for i, p in enumerate(s.get("rescue") or [], 1))
            )
        if finished:
            lines += outcome.describe(root, s)
        elif s.get("phase"):
            lines.append(tr("Сейчас: ") + s["phase"])
        if s.get("hint"):
            lines.append(tr("Что дальше: ") + s["hint"])
        if s.get("advice"):
            lines.append(s["advice"])
        w("jobinfo").update("\n".join(lines))
        log = w("jobstatus")
        log.clear()
        logs = sorted(root.glob("*-agent.log"), key=lambda p: p.stat().st_mtime) if root else []
        if logs:
            log.write(outcome.clean(logs[-1].read_text(encoding="utf8", errors="replace")[-3500:]))
        elif s.get("task"):
            log.write(s["task"])

    def job_report(self, job, msg):
        """Progress from the worker thread: status file first, the table at most twice a second."""
        if job.root:
            state = (
                "testing"
                if tr("проверка") in msg
                else "running"
                if tr("попытка") in msg or tr("журнал") in msg
                else None
            )
            fields = dict(phase=msg[:120])
            if state:
                fields["state"] = state
            if tr("попытка") in msg:
                try:
                    fields["attempt"] = int(msg.split(tr("попытка "))[1].split("/")[0])
                except (IndexError, ValueError):
                    pass
            write_status(job.root, **fields)
        if time.monotonic() - self.job_refresh_at > 0.5:
            self.job_refresh_at = time.monotonic()
            self.call_from_thread(self.refresh_jobs)

    def enqueue(self, job):
        self.jobq.append(job)
        self.refresh_jobs()
        if self.job is None:
            self.run_worker(self.job_loop(), group="jobs")

    async def job_loop(self):
        while self.jobq and self.is_running:
            job = self.jobq.pop(0)
            self.job = job
            started = time.monotonic()
            try:
                await self.execute_job(job)
            except Exception as e:
                if job.root:
                    write_status(
                        job.root,
                        state="stopped" if isinstance(e, InterruptedError) else "failed",
                        error=str(e)[:400],
                        finished=datetime.now().isoformat(timespec="seconds"),
                    )
                else:
                    self.note(tr("Задание не запущено · {e}", e=e))
            finally:
                self.job = None
                # Weekly and monthly statistics in reports/: numbers only, kept on this computer.
                if job.root:
                    try:
                        await asyncio.to_thread(taskstats.write, work.RUNS, core.ROOT / "reports")
                    except (OSError, ValueError):
                        pass
                if self.is_running:
                    self.refresh_jobs()
                    s = read_status(job.root) if job.root else {}
                    if time.monotonic() - started > 20:
                        desktop.toast(
                            f"{core.NAME} · {job.source.name} · {STATES.get(s.get('state'), tr('остановлено'))}",
                            (s.get("result") or s.get("error") or job.task)[:200],
                        )
                        self.bell()

    async def server_for_jobs(self):
        """Model id, context and URL of a ready server; starts the own server when needed."""
        if not self.s.alive():
            self.launch(self.selection())
        if self.s.active != self.selection() or self.running_args != core.PROFILES[self.s.active[2]]:
            raise ValueError(tr("Выбор модели изменён · примените его на вкладке «Модель»"))
        await self.wait_ready()
        ctx = await asyncio.to_thread(lab.context)
        if ctx < 1024:
            raise ValueError(tr("Не удалось получить окно модели"))
        model = (await asyncio.to_thread(core.api, "/v1/models", None, 8))["data"][0]["id"]
        return model, ctx, core.URL

    async def execute_job(self, job):
        report = lambda msg: self.job_report(job, msg)
        if job.mode == "dev" and job.test == "docker":
            r = await asyncio.to_thread(
                subprocess.run,
                ["docker", "info", "--format", "{{.OSType}}"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if r.returncode or r.stdout.strip() != "linux":
                raise ValueError(tr("Docker Desktop не запущен с Linux-контейнерами"))
        model, ctx, url = await self.server_for_jobs()
        need = work.MIN_CTX[job.harness]
        if ctx < need:
            raise ValueError(
                tr(
                    "Окно модели {ctx}K, а для {v} нужно от {need}K: его служебный текст "
                    "занимает большую часть окна, и на задание не остаётся места. Выберите профиль с окном больше (например Qwen Coding 32K) "
                    "или модель меньше. Чат работает и с маленьким окном.",
                    ctx=ctx // 1024,
                    v=work.HARNESSES[job.harness],
                    need=need // 1024,
                )
            )
        # Evaluated when the job starts: a queued job continues from the job that ran just before it.
        previous = work.last_run(job.source) if job.cont else None
        task = job.task
        if previous:
            done = (
                (previous / "1-task.md").read_text(encoding="utf8", errors="replace").strip()[:1500]
                if (previous / "1-task.md").exists()
                else ""
            )
            task = (
                tr("Это продолжение работы. Изменения прошлого задания уже есть в коде.\nПрошлое задание:\n")
                + done
                + tr("\n\nНовое задание:\n")
                + task
            )
        folder = await asyncio.to_thread(
            work.prepare,
            job.source,
            model,
            url,
            ctx,
            job.mode,
            task,
            report,
            job.test,
            job.agents,
            previous,
            job.facts,
            job.harness,
            job.accept,
        )
        job.root = folder.parent
        write_status(
            job.root,
            state="running",
            source=str(job.source),
            task=job.task,
            mode=job.mode,
            test=job.test,
            continued=previous.name if previous else "",
            started=datetime.now().isoformat(timespec="seconds"),
            model=model,
            context=ctx,
            profile=self.s.active[2] if self.s.active else "",
            advice=await asyncio.to_thread(facts.window_advice, folder, ctx, job.harness),
            accept=(job.root / "accept.txt").read_text(encoding="utf8") if (job.root / "accept.txt").is_file() else "",
        )
        projects.remember_last(job.source)
        self.selected_job = job.root.name
        self.refresh_jobs()
        # Measurements for comparisons with other tools: time, attempts, tokens, test outcome, size of the diff.
        log = self.s.log
        offset = log.stat().st_size if log and log.exists() else 0
        clock = time.monotonic()
        metrics = {}
        try:
            if job.steps and job.mode == "dev":
                report(tr("Составляю план по шагам"))
                steps = await asyncio.to_thread(brief.plan, task, work.baseline_agents(folder), folder)
                write_status(job.root, plan=steps)
                result = await asyncio.to_thread(
                    work.run_steps, folder, task, steps, job.mode, job.test, job.abort, report, metrics
                )
            elif job.ladder:
                result = await asyncio.to_thread(
                    rescue.ladder, folder, task, job.mode, job.test, job.abort, report, metrics
                )
            elif job.rescue:
                result = await asyncio.to_thread(
                    rescue.recover, folder, task, job.mode, job.test, job.abort, report, metrics
                )
            else:
                result = await asyncio.to_thread(
                    work.run_job, folder, task, 1, job.mode, job.test, job.abort, report, metrics
                )
        finally:
            await asyncio.to_thread(packages.drop, job.root)
            await asyncio.to_thread(sandbox.release, job.root)
            stats = await asyncio.to_thread(work.changes, folder)
            prompt, generated = tokens(log, offset)
            write_status(
                job.root,
                changes=stats.strip().splitlines()[-1:] or [],
                seconds=round(time.monotonic() - clock, 1),
                attempts=metrics.get("attempts"),
                tests_passed=metrics.get("tests"),
                prompt_tokens=prompt,
                generated_tokens=generated,
                steps=metrics.get("steps"),
                done_steps=metrics.get("done_steps"),
                isolated=metrics.get("isolated"),
                why=metrics.get("why", ""),
                rescue=metrics.get("rescue", []),
                rung=metrics.get("rung"),
                rungs=metrics.get("rungs", []),
                runs=metrics.get("runs"),
                patch_bytes=(job.root / "changes.patch").stat().st_size if (job.root / "changes.patch").exists() else 0,
            )
        nochange = result.startswith(work.NOCHANGE)
        if nochange:
            hint = tr(
                "Агент не изменил файлы. Откройте «Ответ агента»: возможно, он только описал решение. Уточните задание и запустите снова."
            )
        elif job.mode == "read":
            hint = tr("Анализ завершён. Исходный проект не изменялся.")
        else:
            hint = tr(
                "Проверьте правки. «Перенести в проект…» применит их; следующее задание с галочкой «Продолжить» начнётся с них."
            )
        write_status(
            job.root,
            state="nochange" if nochange else "done",
            result=result,
            hint=hint,
            finished=datetime.now().isoformat(timespec="seconds"),
        )

    def hide_job(self):
        """Takes a finished job out of the table. Its copy and edits stay and are listed under the previous runs."""
        key = self.selected_job
        root = work.RUNS / key if key and key[:1].isdigit() else None
        if root is None or not root.is_dir():
            raise ValueError(tr("Выберите завершённое задание в таблице."))
        if self.job and self.job.root == root:
            raise ValueError(tr("Задание ещё выполняется."))
        (root / "hidden.txt").write_text("", encoding="utf8")
        self.selected_job = None
        self.refresh_jobs()
        self.note(
            tr("Задание убрано из списка. Копия и правки остались в «Предыдущих запусках», там же их можно удалить.")
        )

    async def report_problem(self):
        rows = [(k, s) for k, s in self.job_rows() if k[:1].isdigit()]
        try:
            _, model, profile = self.selection()
            running = f"{model.name} · {profile}"
        except (ValueError, AttributeError, TypeError):
            running = ""
        if self.hw is None:
            self.hw = await asyncio.to_thread(hardware.detect)
        path = core.ROOT / "problem-report.txt"
        path.write_text(outcome.report(core, self.hw, running, rows, self.problem_message), encoding="utf-8-sig")
        system.open_path(path)
        webbrowser.open("https://github.com/imurd/imurd-ai/issues/new")
        self.note(
            tr(
                "Отчёт открыт: прочитайте его, скопируйте на открывшуюся страницу или отправьте автору. Сама программа ничего не отправила."
            )
        )

    def stop_job(self):
        key = self.selected_job
        queued = next((j for j in self.jobq if j.key == key), None)
        if queued:
            self.jobq.remove(queued)
            self.note(tr("Задание убрано из очереди"))
        elif self.job and (key == self.job.key or (self.job.root and key == self.job.root.name)):
            self.job.abort.set()
            self.note(tr("Останавливаю задание · агент завершится в течение нескольких секунд"))
        else:
            raise ValueError(tr("Выберите задание из очереди или работающее"))
        self.refresh_jobs()
