# SPDX-License-Identifier: MIT
"""Reuse expensive pixel observations only inside one execution, never its source binding."""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from hashlib import sha256


_last = ContextVar("scientific_ppt_last_reference_observation", default=None)


@contextmanager
def inspection_scope():
    """One private entry per call. No source image bytes or process-global cache."""
    token = _last.set({})
    try:
        yield
    finally:
        _last.reset(token)


def observe(data, measure):
    memo = _last.get()
    if memo is None:
        return measure(data)
    # The sole supported computation takes only bytes (no crop, thresholds,
    # policy or request-specific settings). Never reuse a different evaluator.
    key = (measure, sha256(data).digest())
    if memo.get("key") == key:
        return deepcopy(memo["observation"])
    result = measure(data)
    memo.clear()
    memo.update(key=key, observation=deepcopy(result))
    return result
