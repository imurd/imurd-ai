"""Search over the person's documents in the browser chat: a small embedding model (Qwen3-Embedding 0.6B, Apache-2.0)
in its own llama-server beside the chat's router, on the processor, so the video memory stays with the chat model.
The page keeps the documents, their pieces and vectors itself (IndexedDB) and asks this server for the vectors."""

import socket
import subprocess
from datetime import datetime
from pathlib import Path

import children
import core
import updates

REPO = "Qwen/Qwen3-Embedding-0.6B-GGUF"
FILE = "Qwen3-Embedding-0.6B-Q8_0.gguf"
SIZE = 639150592
PORT = core.PORT + 1
URL = f"http://127.0.0.1:{PORT}"


def model():
    """The embedding model on the disk, or None."""
    folder = core.ROOT / "models" / ("models--" + REPO.replace("/", "--")) / "snapshots"
    return next((p for p in sorted(folder.glob("*/" + FILE)) if p.is_file()), None)


def fetch(report):
    """Downloads the model, checked by SHA-256 like the others."""
    return updates.fetch_model(core.ROOT / "models", REPO, FILE, report)


def args(exe, path):
    # Pooling "last" and a large batch, as the model's card asks: a whole piece is embedded in one pass.
    return [
        str(exe),
        "-m",
        str(path),
        "--embedding",
        "--pooling",
        "last",
        "-c",
        "8192",
        "-b",
        "8192",
        "-ub",
        "8192",
        "-np",
        "1",
        "-ngl",
        "0",
        "--host",
        "127.0.0.1",
        "--port",
        str(PORT),
    ]


class Server:
    """The embedding server, started with the chat and stopped with it."""

    proc = None
    log = None

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, exe):
        """True when started; False without the model or with the port taken (the chat opens without search)."""
        path = model()
        if self.alive():
            return True
        if path is None:
            return False
        with socket.socket() as s:
            s.settimeout(0.35)
            if s.connect_ex(("127.0.0.1", PORT)) == 0:
                return False
        core.LOGS.mkdir(parents=True, exist_ok=True)
        self.log = core.LOGS / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + "-docsearch.log")
        with self.log.open("wb") as f:
            self.proc = subprocess.Popen(
                args(exe, path),
                cwd=Path(exe).parent,
                stdin=subprocess.DEVNULL,
                stdout=f,
                stderr=subprocess.STDOUT,
                **children.options(),
            )
        children.bind(self.proc)
        return True

    def stop(self):
        if self.alive():
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.proc = None
