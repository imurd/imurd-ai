import check_support

check_support.isolate()
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import whatsnew

OLD = """----- common params -----

-h,    --help, --usage                  print usage and exit
--spec-type none,draft-simple,draft-mtp
                                        comma-separated list of types of speculative decoding to use (default:
                                        none)
-c,    --ctx-size N                     size of the prompt context (default: 0, 0 = loaded from model)
--old-flag                              gone soon
"""
NEW = (
    OLD.replace("none,draft-simple,draft-mtp", "none,draft-simple,draft-mtp,ngram-mod")
    .replace("(default: 0, 0", "(default: 4096, 0")
    .replace(
        "--old-flag                              gone soon\n",
        "-cdisk, --cache-disk PATH             directory of the disk prompt cache\n",
    )
)
o, n = whatsnew.options(OLD), whatsnew.options(NEW)
assert set(o) == {"--usage", "--spec-type", "--ctx-size", "--old-flag"} and o["--ctx-size"][0] == [
    "-c",
    "--ctx-size",
], o
report = "\n".join(whatsnew.compare(o, n))
assert "`-cdisk, --cache-disk` PATH directory of the disk prompt cache" in report, report
assert "`--old-flag`" in report.split("## Removed")[1], report
assert "`--spec-type`: new values: ngram-mod" in report, report
assert "`--ctx-size`: default 0, 0 = loaded from model → 4096, 0 = loaded from model" in report, report
assert whatsnew.compare(o, o) == ["No changes in the options."]
print("whatsnew PASS")
