"""Read policy shared by Change Plan and reference resolution."""

from contextlib import contextmanager
from contextvars import ContextVar

_inputs = ContextVar("model_change_inputs", default=None)

_roots = ContextVar("model_change_index_roots", default=None)

_metadata = ContextVar("model_change_metadata", default=None)


_active = ContextVar("model_change_reads", default=False)


def active():
    return _active.get()


@contextmanager
def change_reads(root=None, reads=None, models=None, *, metadata=None):
    token = _active.set(True)
    cache = _metadata.set(metadata if metadata is not None else _metadata.get() or {})
    inputs = _inputs.set(
        (root, reads, models or {}) if root is not None else _inputs.get()
    )
    try:
        yield
    finally:
        _metadata.reset(cache)
        _inputs.reset(inputs)
        _active.reset(token)


def index_root(root):
    return (_roots.get() or {}).get(root, root)


@contextmanager
def index_stage(root, stage):
    token = _roots.set({**(_roots.get() or {}), stage: index_root(root)})
    try:
        yield
    finally:
        _roots.reset(token)


def inputs_for(root):
    value = _inputs.get()
    return value if value is not None and value[0] == root else (root, None, {})


def metadata():
    return _metadata.get()


def read_identity(reads):
    return getattr(reads, "cache_identity", reads)


def candidate_snapshots(root, reads):
    selected = inputs_for(root)[1]
    if selected is not None and read_identity(selected) is read_identity(reads):
        return (metadata() or {}).get("snapshots", {})
    return {}


def inventory_changes(root, reads):
    selection = (metadata() or {}).get("inventory_selection")
    if selection is not None and selection[:2] == (root, read_identity(reads)):
        return selection[2]
    return frozenset()
