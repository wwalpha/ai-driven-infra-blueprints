"""Deterministic discovery without following symbolic links."""

import os
from pathlib import Path


def _raise_walk_error(error: OSError) -> None:
    raise error


def discover(root: Path) -> list[Path]:
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f"input directory is unavailable or a symbolic link: {root}")
    logs = []
    for directory, subdirs, files in os.walk(root, onerror=_raise_walk_error):
        folder = Path(directory)
        subdirs[:] = sorted(
            name for name in subdirs if not (folder / name).is_symlink()
        )
        for name in files:
            path = folder / name
            if path.suffix == ".log" and not path.is_symlink() and path.is_file():
                logs.append(path)
    return sorted(logs, key=lambda path: path.relative_to(root).as_posix())
