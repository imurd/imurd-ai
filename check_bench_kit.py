import check_support

check_support.isolate()
import importlib.util
import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("kit_run", ROOT / "tools" / "bench_kit" / "run.py")
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)

# The report has no user name and no paths of this computer.
home = str(Path.home())
user = os.environ.get("USERNAME") or os.environ.get("USER") or "someone"
text = kit.clean(f"error in {home}\\proj\\a.py and {home.replace(chr(92), '/')}/b and D:\\work\\x.py by {user.upper()}")
assert home not in text and home.replace("\\", "/") not in text and "D:\\work" not in text, text
if len(user) > 2:
    assert user.lower() not in text.lower(), text
print("clean PASS")

with tempfile.TemporaryDirectory() as d:
    log = Path(d) / "s.log"
    log.write_text(
        "slot print_timing: id  0 | task 0 | prompt eval time =  817.84 ms /  2064 tokens (    0.40 ms per token,  2523.73 tokens per second)\n"
        "slot print_timing: id  0 | task 0 |        eval time =  900.00 ms /    90 tokens (   10.00 ms per token,   100.00 tokens per second)\n",
        encoding="utf8",
    )
    assert kit.speeds(Path(d)) == {"prompt_tok_s": 2523.7, "gen_tok_s": 100.0}, kit.speeds(Path(d))
print("speeds PASS")
report = dict(
    version="x",
    date="d",
    minutes=3,
    os="Windows",
    cpu="CPU",
    hardware=dict(gpus=[], cuda=None, ram_gib=8, cores=4, threads=8, arch="amd64"),
    model="m.gguf",
    profile="p",
    speed=dict(prompt_tok_s=30, gen_tok_s=5),
    rows=[
        dict(
            part="kids",
            task="piano",
            solved=True,
            checks=True,
            seconds=60,
            prompt_tokens=1,
            generated_tokens=2,
            result="ok",
        )
    ],
)
t = kit.table(report)
assert "| kids | piano | да | 60 | 1+2 | ok |" in t and "Решено 1 из 1." in t and "видеокарта: нет" in t, t
print("table PASS")
# The kit runs inside the program folder; elsewhere it says so and stops.
assert kit.APP == ROOT / "tools" and not (kit.APP / "core.py").is_file()
try:
    kit.main()
    raise AssertionError("ran outside the program")
except SystemExit as e:
    assert "внутрь папки imurd AI" in str(e), e
print("bench kit PASS")
