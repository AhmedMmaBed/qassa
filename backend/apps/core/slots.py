"""One at a time over the whole server. It has few workers and the tills share them, so slow work may hold one of them at most."""
import uuid
from contextlib import contextmanager

from django.core.cache import cache


@contextmanager
def slot(key: str, seconds: int):
    """True for the one who got it. `seconds` frees it when a worker dies in the middle, so it must be more than the work can take."""
    mine = uuid.uuid4().hex
    got = cache.add(key, mine, seconds)
    try:
        yield got
    finally:
        if got and cache.get(key) == mine:
            cache.delete(key)
