"""Run integration tests in a new, disposable schema inside the configured demo database."""

import os
import sys
from subprocess import call

if __name__ == "__main__":
    os.environ["TRACE_TEST_POSTGRES"] = os.environ["TRACE_DB"]
    raise SystemExit(call([sys.executable, "-m", "pytest", "-q", "tests/integration"]))
