"""imurd-check and imurd-rm for the agent: the project's checks, isolated, and the deletion of the files listed in
.imurd-delete. Started from the commands imurd puts in PATH of OpenCode; the last argument is the run folder of the copy."""

import sys

import work

if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--rm":
        sys.exit(work.remove_listed(sys.argv[2]))
    sys.exit(work.live_check(sys.argv[1]) if len(sys.argv) == 2 else 2)
