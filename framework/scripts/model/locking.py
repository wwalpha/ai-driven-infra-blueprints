"""Process and thread locking shared by Model publication and Review checkpoints."""

import hashlib
import os
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from importlib import import_module
from pathlib import Path
from typing import Callable

from sync_progress import phase, thread_lock
from utils.type_contracts import JsonObject

if os.name == "nt":
    import msvcrt
else:
    import fcntl

_locks = {}
_guard = threading.Lock()
_local = threading.local()


def held_journal(root: Path) -> Path | None:
    return getattr(_local, "depths", {}).get(str(root.resolve()))


@contextmanager
def publication_lock(
    root: Path,
    *,
    read_only: bool = False,
    recovery_check: Callable[[JsonObject], None] | None = None,
    import_recovery: bool = False,
) -> Iterator[Path]:
    """OS releases the lock on process exit; restore an interrupted batch before reads."""
    key = str(root.resolve())
    with _guard:
        lock = _locks.setdefault(key, threading.RLock())
    with thread_lock(lock):
        depths = getattr(_local, "depths", {})
        _local.depths = depths
        if key in depths:
            yield depths[key]
            return
        directory = Path(tempfile.gettempdir()) / "blueprint-model-publication"
        directory.mkdir(parents=True, exist_ok=True)
        name = hashlib.sha256(key.encode()).hexdigest()
        journal = directory / (name + ".json")
        with (directory / (name + ".lock")).open("a+b") as stream:
            if os.name == "nt":
                stream.seek(0)
                stream.write(b"0")
                stream.flush()
                stream.seek(0)
                try:
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError:
                    with phase("publication-lock", status="lock-wait"):
                        msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
            else:
                try:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    with phase("publication-lock", status="lock-wait"):
                        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            depths[key] = journal
            try:
                if journal.is_file():
                    if read_only:
                        raise ValueError(
                            "pending Model publication recovery; read-only analysis stopped"
                        )
                    import_module("model.sources")._recover_publication(
                        root, journal, recovery_check, import_recovery
                    )
                yield journal
            finally:
                del depths[key]
                if os.name == "nt":
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
