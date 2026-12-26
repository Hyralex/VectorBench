"""Entry point for the portable Windows desktop build."""

import sys

from vectorbench.__main__ import main


if __name__ == "__main__":
    if not any(arg.split("=")[0] == "--scenario" for arg in sys.argv):
        sys.argv.append("--gui")
    main()
