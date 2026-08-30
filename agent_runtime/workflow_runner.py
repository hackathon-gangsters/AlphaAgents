"""In-container workflow entrypoint (per-job Docker sandbox).

Runs inside the ``alphaagent-workflow`` image, one process per job.  Option (a):
input arrives as JSON on the ``K2_JOB_INPUT`` env var and the result is emitted
to stdout as a single base64 line prefixed with ``SANDBOX_RESULT_PREFIX`` — the
child has **no store/Redis access**.  Secrets are provided as env vars.
"""

from __future__ import annotations

import base64
import json
import os
import sys

from agent_runtime.config import worker_secrets
from agent_runtime.constants import ENV_JOB_INPUT, SANDBOX_RESULT_PREFIX
from agent_runtime.models import JobSpec
from agent_runtime.workflow import run_workflow


def main() -> int:
    #  ------------> WORKFLOW START HERE <------------
    # PLACEHOLDER WORKFLOW CODE: REPLACE WITH YOUR OWN
    payload = json.loads(os.environ[ENV_JOB_INPUT])
    spec = JobSpec(**payload["spec"])
    skills = payload.get("skills", [])

    result = run_workflow(spec, skills, worker_secrets())

    encoded = base64.b64encode(result.model_dump_json().encode("utf-8")).decode()
    print(SANDBOX_RESULT_PREFIX + encoded)
    return 0


if __name__ == "__main__":
    sys.exit(main())
