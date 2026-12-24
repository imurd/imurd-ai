"""imurd AI: start here (start.bat, start.sh and imurd.exe run this file). The program is the console in console.py."""

import sys

if __name__ == "__main__":
    if sys.argv[1:2] == ["--version"]:
        import core

        print(f"{core.NAME} {core.VERSION}")
        sys.exit(0)
    import console

    sys.exit(console.main(sys.argv[1:]))
