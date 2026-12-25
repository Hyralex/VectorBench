"""Entry point for the portable Windows desktop build."""

import sys

from vectorbench.__main__ import main


if __name__ == "__main__":
    sys.argv.append("--gui")
    main()
