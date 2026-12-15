"""`python -m budget_app <command>`로 실행할 때의 진입점."""

import sys

from budget_app.cli import main

if __name__ == "__main__":
    sys.exit(main())
