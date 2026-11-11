"""How many worker processes a multi-process run may use.

Galai's offline runs (simulate, fleet, views) solve one plan per process on
one HiGHS thread each. On a shared laptop they must not take every core:
the default is min(6, half the cores); GALAI_WORKERS overrides it. Results
do not depend on it: plans stop on proof or on a node limit, not on time.
"""

import os

MAX_DEFAULT = 6


def default_workers() -> int:
    env = os.environ.get("GALAI_WORKERS")
    if env:
        return max(1, int(env))
    return max(1, min(MAX_DEFAULT, (os.cpu_count() or 2) // 2))
