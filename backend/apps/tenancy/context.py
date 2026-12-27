"""Request/task-local tenant context. Set only by trusted server code after membership verification."""
from contextlib import contextmanager
from contextvars import ContextVar

_tenant_id: ContextVar[int | None] = ContextVar("tenant_id", default=None)
_membership = ContextVar("membership", default=None)
_register: ContextVar[int | None] = ContextVar("register", default=None)   # the till this request came from (header X-Register)


# what one request has already worked out (the features in use): None outside requests, so tasks, commands and tests always read afresh
_memo: ContextVar[dict | None] = ContextVar("memo", default=None)


def remember(key, work):
    kept = _memo.get()
    if kept is None:
        return work()
    if key not in kept:
        kept[key] = work()
    return kept[key]


def forget():
    if _memo.get() is not None:
        _memo.set({})


def start_memo(on: bool):
    _memo.set({} if on else None)


def get_tenant_id() -> int | None:
    return _tenant_id.get()


def get_membership():
    return _membership.get()


def get_register() -> int | None:
    return _register.get()


def set_register(register_id: int | None):
    _register.set(register_id)


def set_context(tenant_id, membership=None):
    return _tenant_id.set(tenant_id), _membership.set(membership)


def reset_context(tokens):
    t1, t2 = tokens
    _tenant_id.reset(t1)
    _membership.reset(t2)


def clear_context():
    _tenant_id.set(None)
    _membership.set(None)
    _register.set(None)


@contextmanager
def tenant_context(tenant_id, membership=None):
    """Use in services, Celery tasks and tests: `with tenant_context(t.id): ...`"""
    tokens = set_context(tenant_id, membership)
    try:
        yield
    finally:
        reset_context(tokens)
