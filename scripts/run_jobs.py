"""Runs the queued jobs of the local API every few seconds, as the external cron does in production.

Usage: just jobs-dev (`just api-dev` starts it by itself)

Without it nothing queued ever happens: a gate movement never reaches DynamoDB, where the gate's
screens read it, and no email is written. Development only: it calls the API of this machine.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from typing import Final

from mi_conjunto.settings import JobRunnerSettings

URL: Final = "http://127.0.0.1:8000/internal/jobs/run"
EVERY_SECONDS: Final = 3
TIMEOUT_SECONDS: Final = 60  # a call may use its whole 20-second budget


def _run_once(request: urllib.request.Request) -> None:
    """Says what ran and what failed; a quiet queue and an API that is restarting say nothing."""
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as answer:
            report = json.load(answer)
    except urllib.error.HTTPError as error:
        print(f"jobs: the API answered {error.code}", flush=True)
    except OSError:
        return
    else:
        if report["processed"]:
            print(f"jobs: {report['processed']} run, {report['failed']} failed", flush=True)


def main() -> int:
    secret = JobRunnerSettings().job_runner_secret.get_secret_value()
    request = urllib.request.Request(
        URL, method="POST", headers={"Authorization": f"Bearer {secret}"}
    )
    try:
        while True:
            _run_once(request)
            time.sleep(EVERY_SECONDS)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
