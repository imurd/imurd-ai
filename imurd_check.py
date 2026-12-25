"""imurd-check: the project's checks, isolated, for the agent of an interactive session. Started from the command that
imurd puts in PATH of OpenCode; the argument is the run folder of the copy."""

import sys

import work

if __name__ == "__main__":
    sys.exit(work.live_check(sys.argv[1]) if len(sys.argv) == 2 else 2)
