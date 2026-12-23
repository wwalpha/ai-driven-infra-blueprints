#!/usr/bin/env python3
"""Focused checks; test sources define the current verification responsibilities."""

import io
import runpy
import shlex
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext, redirect_stdout
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from deploy import cli_guidance as G
from support.worktree_python_fixtures import (
    Path,
    blocked,
    fake_run,
    importlib,
    json,
    patch,
    py,
    sys,
    tempfile,
    wt,
)
from worktree import worktree_runner as runner

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")


@pytest.mark.parametrize("code", [0, 2, 7, 130])
def check_runner_windows_exit_propagation(code):
    with (
        patch.object(runner.worktree_python, "runtime", return_value=None),
        patch.object(runner.sys, "platform", "win32"),
        patch.object(runner.os, "execvpe", side_effect=AssertionError("Windows must wait")),
    ):
        assert runner.main(["-c", f"raise SystemExit({code})"]) == code


def check_runner_argument_transparency_and_errors(capsys):
    args = ["-m", "module", "--task-id", "a b", "--", "-B"]
    env = {"PATH": "/example"}
    with (
        patch.object(runner.worktree_python, "runtime", return_value=(Path("/python"), env)) as runtime,
        patch.object(runner.sys, "platform", "linux"),
        patch.object(runner.os, "execvpe") as execute,
    ):
        runner.main(args)
        runtime.assert_called_once_with(Path.cwd().resolve())
        assert execute.call_args.args == ("/python", ["/python", *args], env)
        runner.main(["--command", "ruff", "check", "--task-id", "a b"])
        assert execute.call_args.args == ("ruff", ["ruff", "check", "--task-id", "a b"], env)
        assert runner.main(["--command"]) == 1
        assert "requires a CLI" in capsys.readouterr().err
    with patch.object(runner.worktree_python, "runtime", side_effect=ValueError("bad setup")):
        assert runner.main([]) == 1
        assert "bad setup" in capsys.readouterr().err


def check_runner_fallback():
    with (
        patch.object(runner.worktree_python, "runtime", return_value=None),
        patch.object(runner.sys, "platform", "linux"),
        patch.object(runner.os, "execvpe") as execute,
    ):
        runner.main(["-c", "pass"])
        assert execute.call_args.args[1] == [sys.executable, "-c", "pass"]


def check_environment():
    with patch.dict(
        py.os.environ,
        {"VIRTUAL_ENV": "foreign", "PYTHONHOME": "foreign", "PYTHONPATH": "foreign"},
    ):
        env = py.environment()
        assert not any(
            name in env for name in ("VIRTUAL_ENV", "PYTHONHOME", "PYTHONPATH")
        )
        assert env["PATH"].split(py.os.pathsep)[0] == str(py.python_path().parent)


def _check_pdf_native_optional_import_module(name):
    if name == "weasyprint":
        raise OSError("cannot load library 'libgobject-2.0-0': error 0x7e")


def _check_pdf_native_optional_run(command, root, env):
    if "-c" in command:
        exec(command[-1], {})
    return ""


def check_pdf_native_optional():
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        requirements = root / py.REQUIREMENTS
        requirements.parent.mkdir(parents=True)
        requirements.write_text("PyYAML==6.0.3\nweasyprint==70.0\n", encoding="utf-8")
        import_module = _check_pdf_native_optional_import_module
        run = _check_pdf_native_optional_run
        with (
            patch.object(py, "run", side_effect=run) as commands,
            patch.object(
                importlib, "import_module", side_effect=import_module
            ) as imports,
            patch.object(
                importlib.metadata,
                "version",
                side_effect={"PyYAML": "6.0.3", "weasyprint": "70.0"}.__getitem__,
            ) as versions,
        ):
            py.verify(root, root / ".venv")
            assert commands.call_args_list[0].args[0][-2:] == ["pip", "check"]
            assert "weasyprint" not in [call.args[0] for call in imports.call_args_list]
            assert "weasyprint" in [call.args[0] for call in versions.call_args_list]
            imports.side_effect = ImportError("core dependency is broken")
            blocked(
                lambda: py.verify(root, root / ".venv"), "core dependency is broken"
            )
            imports.side_effect = import_module
            versions.side_effect = lambda name: "wrong"
            blocked(
                lambda: py.verify(root, root / ".venv"), "requirement versions differ"
            )
    print(
        "Missing PDF native library allowed; core imports, pip check and pinned PDF version retained: PASS"
    )


@pytest.mark.parametrize("encoding", ["cp932", "utf-8"])
@pytest.mark.parametrize("stderr", [False, True])
@pytest.mark.parametrize("returncode", [0, 7])
def check_output_decoding(tmp_path, encoding, stderr, returncode):
    output = "セットアップ出力\n".encode(encoding).decode("utf-8", errors="replace")
    error = (
        "エラー詳細\n".encode(encoding).decode("utf-8", errors="replace")
        if stderr
        else ""
    )
    result = SimpleNamespace(returncode=returncode, stdout=output, stderr=error)
    with patch.object(py.subprocess, "run", return_value=result) as run:
        if returncode:
            with pytest.raises(ValueError) as caught:
                py.run(["python", "setup"], tmp_path)
            assert str(caught.value).endswith(error or output)
            assert "command failed (7)" in str(caught.value)
        else:
            assert py.run(["python", "setup"], tmp_path) == output.strip()
    assert run.call_args.kwargs == dict(
        cwd=tmp_path, env=None, capture_output=True, encoding="utf-8", errors="replace"
    )


def check_module_identity():
    scripts = str(Path(py.__file__).resolve().parents[1])
    for order in (("worktree.worktree_task", "worktree.worktree_pr"), ("worktree.worktree_pr", "worktree.worktree_task"), ("worktree.worktree_runner", "worktree.worktree_task"), ("worktree.worktree_task", "worktree.worktree_runner")):
        code = ("import importlib, sys; sys.path.insert(0, sys.argv[1]); "
                "a = importlib.import_module(sys.argv[2]); b = importlib.import_module(sys.argv[3]); "
                "from utils.script_loader import module; "
                "assert a is module(sys.argv[2].replace('.', '/') + '.py', sys.argv[2]); "
                "assert b is module(sys.argv[3].replace('.', '/') + '.py', sys.argv[3])")
        subprocess.run([sys.executable, "-I", "-B", "-c", code, scripts, *order], check=True)

    code = (
        "import runpy, sys; from unittest.mock import patch; "
        "sys.path.insert(0, sys.argv[1]); cli = sys.argv[1] + '/worktree-cli.py'; "
        "sys.argv = [cli, 'run', '-c', 'pass']; "
        "from worktree import worktree_python; "
        "worktree_python.runtime = lambda root: None; "
        "with_patch = patch('os.execvpe'); with_patch.start(); "
        "exec(\"try:\\n runpy.run_path(cli, run_name='__main__')\\nexcept SystemExit:\\n pass\"); "
        "assert 'worktree.worktree_task' not in sys.modules; "
        "assert 'worktree.worktree_pr' not in sys.modules"
    )
    subprocess.run([sys.executable, "-I", "-B", "-c", code, scripts], check=True)
    main = runpy.run_path(str(Path(scripts) / "worktree-cli.py"))["main"]
    for operation in ("create", "setup", "finalize", "cleanup", "branch-delete", "sync-base", "sync-latest-base", "pr-select", "pr-update", "pr-sync-base", "pr-merge", "pr-status", "pr-close", "pr-draft", "pr-ready"):
        with patch.object(sys, "argv", ["worktree-cli.py", operation]), patch.object(wt, "main", return_value=19) as lifecycle:
            assert main() == 19
            lifecycle.assert_called_once_with()


@pytest.mark.parametrize(
    "field,value,message",
    [
        ("state", None, "state missing"),
        ("status", None, "missing or failed"),
        ("status", "failed", "missing or failed"),
        ("kind", None, "unsupported"),
        ("kind", "global", "unsupported"),
        ("kind", "venv", "unsupported"),
        ("kind", "unknown", "unsupported"),
        ("interpreter", "foreign", "registration mismatch"),
        ("bin", "foreign", "registration mismatch"),
    ],
)
def check_runtime_registration(tmp_path, field, value, message):
    target = tmp_path / ".worktrees/example"
    directory = tmp_path / ".worktrees/.blueprint/python-env"
    state = dict(
        task_id="example",
        worktree=str(target),
        python_setup=py.setup_result(directory, False),
    )
    path = directory.parent / "tasks/example.json"
    path.parent.mkdir(parents=True)
    if field != "state":
        state["python_setup"][field] = value
        path.write_text(json.dumps(state))
    with (
        patch.object(py.wt, "repository", return_value=(target, None, tmp_path)),
        patch.object(py.wt, "_load", return_value=(tmp_path, None, path, state)),
        patch.object(
            py, "run", side_effect=AssertionError("runtime must not launch Python")
        ),
    ):
        blocked(lambda: py.runtime(target), message)


def _setup_failure_run(stage, command, root, env=None):
    if stage in command:
        raise ValueError("fixture " + stage + " failed")
    return fake_run(command, root, env)


def _setup_failure_mkdir(original, stage, path, *args, **kwargs):
    if stage == "permission" and path.name == "python-env.setup-lock":
        raise PermissionError("fixture permission denied")
    return original(path, *args, **kwargs)


@pytest.mark.parametrize(
    "stage", ["venv", "install", "verify", "permission", "exception", "interrupt"]
)
def check_setup_failure_recovery(tmp_path, stage):
    target = tmp_path / ".worktrees/example"
    shared = tmp_path / ".worktrees/.blueprint/python-env"
    path = shared.parent / "tasks/example.json"
    path.parent.mkdir(parents=True)
    for root in (tmp_path, target):
        requirements = root / py.REQUIREMENTS
        requirements.parent.mkdir(parents=True, exist_ok=True)
        requirements.write_text("", encoding="utf-8")
    state = dict(task_id="example", worktree=str(target), merged=None)
    failure = (
        AttributeError("unexpected setup error")
        if stage == "exception"
        else KeyboardInterrupt()
    )
    mkdir = partial(_setup_failure_mkdir, Path.mkdir, stage)
    with (
        patch.object(wt, "load", return_value=(tmp_path, None, path, state)),
        patch.object(py.wt, "local_checkout", return_value=SimpleNamespace(root=target)),
        patch.object(wt, "lifecycle_lock", return_value=nullcontext()),
        patch.object(py, "shared_directory", return_value=shared),
        patch.object(py, "probe"),
        patch.object(py, "run", side_effect=partial(_setup_failure_run, stage)),
        patch.object(
            py,
            "verify",
            side_effect=ValueError("fixture verify failed")
            if stage == "verify"
            else None,
        ),
        patch.object(Path, "mkdir", autospec=True, side_effect=mkdir),
    ):
        with (
            patch.object(py, "setup", side_effect=failure)
            if stage in {"exception", "interrupt"}
            else nullcontext()
        ):
            blocked(lambda: wt.setup(tmp_path, "example"), "Python setup failed")
        assert json.loads(path.read_text())["python_setup"]["status"] == "failed"
        assert not (shared / ".blueprint-ready").exists()
    with (
        patch.object(py, "shared_directory", return_value=shared),
        patch.object(py, "probe"),
        patch.object(py, "verify") as verify,
        patch.object(py, "run", side_effect=fake_run) as commands,
    ):
        assert py.setup(target, {})["installed"]
        count = commands.call_count
        assert not py.setup(target, {})["installed"]
        assert commands.call_count == count
        assert verify.call_count == 1
        assert sum("install" in c.args[0] for c in commands.call_args_list) == 1


def check_setup_lock_timeout(tmp_path):
    shared = tmp_path / "python-env"
    lock = shared.with_name("python-env.setup-lock")
    lock.mkdir()
    with (
        patch.object(py, "shared_directory", return_value=shared),
        patch.object(py.time, "monotonic", side_effect=[0, 301]),
        patch.object(
            py.time, "sleep", side_effect=AssertionError("timeout must not sleep")
        ),
    ):
        blocked(lambda: py.setup(tmp_path, {}), "shared Python setup lock busy")
    assert lock.is_dir() and not shared.exists()
    path = tmp_path / "example.json"
    task_lock = path.with_suffix(".setup-lock")
    task_lock.mkdir()
    with patch.object(wt, "load", return_value=(tmp_path, None, path, {})):
        blocked(lambda: wt.setup(tmp_path, "example"), "Python setup busy")
    assert task_lock.is_dir()


@pytest.mark.parametrize(
    "name",
    [
        "directory",
        ".blueprint-owner",
        ".blueprint-ready",
        py.APPLIED,
        py.APPLIED + ".tmp",
        "pyvenv.cfg",
        "bin",
    ],
)
def check_shared_symlinks(tmp_path, name):
    shared, external = tmp_path / "python-env", tmp_path / "external"
    shared.mkdir()
    external.mkdir()
    (shared / ".blueprint-owner").write_text(str(shared))
    (shared / ".blueprint-ready").write_text(str(shared))
    path = (
        shared
        if name == "directory"
        else shared / (py.python_path(shared).parent.name if name == "bin" else name)
    )
    if path == shared:
        for child in shared.iterdir():
            child.unlink()
        shared.rmdir()
    elif path.exists():
        path.unlink()
    path.symlink_to(external, target_is_directory=True)
    blocked(lambda: py.shared_ready(shared), "symlink")
    assert path.is_symlink() and not list(external.iterdir())
    marker = external / "keep"
    marker.write_bytes(b"external data")
    with (
        patch.object(py, "shared_directory", return_value=shared),
        patch.object(py, "run") as launch,
    ):
        blocked(lambda: py.setup(tmp_path, {}), "symlink")
    launch.assert_not_called()
    TestCase().assertEqual(marker.read_bytes(), b"external data")
    TestCase().assertEqual(sorted(item.name for item in external.iterdir()), ["keep"])


@pytest.mark.parametrize(
    "problem", ["unknown", "executable", "configuration", "marker"]
)
def check_shared_completion(tmp_path, problem):
    shared = tmp_path / "python-env"
    shared.mkdir()
    (shared / ".blueprint-ready").write_text(str(shared))
    if problem != "unknown":
        (shared / ".blueprint-owner").write_text(str(shared))
    if problem in {"configuration", "marker"}:
        py.python_path(shared).parent.mkdir()
        py.python_path(shared).touch()
    if problem == "marker":
        (shared / ".blueprint-ready").write_text("foreign")
    expected = {
        "unknown": "unknown shared",
        "executable": "executable missing",
        "configuration": "configuration missing",
        "marker": "invalid shared",
    }
    blocked(lambda: py.shared_ready(shared), expected[problem])
    assert shared.is_dir()


@pytest.fixture
def shared_environment(tmp_path):
    target = tmp_path / ".worktrees/example"
    directory = tmp_path / ".worktrees/.blueprint/python-env"
    directory.mkdir(parents=True)
    for name in (".blueprint-owner", ".blueprint-ready"):
        (directory / name).write_text(str(directory), encoding="utf-8")
    fake_run(["venv", str(directory)], tmp_path)
    for root in (tmp_path, target):
        requirements = root / py.REQUIREMENTS
        requirements.parent.mkdir(parents=True, exist_ok=True)
        requirements.write_text("example==2\n", encoding="utf-8")
    with patch.object(py, "shared_directory", return_value=directory):
        yield tmp_path, target, directory


@pytest.mark.parametrize(
    "hash_state,versions,install",
    [
        ("same", {}, False),
        ("old", {"example": None}, True),
        ("old", {"example": "1"}, True),
        ("old", {"example": "2"}, False),
        ("missing", {"example": "2"}, False),
        ("missing", {"example": None}, True),
    ],
)
def check_dependency_sync(shared_environment, hash_state, versions, install):
    primary, target, directory = shared_environment
    marker = directory / py.APPLIED
    content = (primary / py.REQUIREMENTS).read_bytes()
    if hash_state != "missing":
        marker.write_text(
            py.hashlib.sha256(content).hexdigest() if hash_state == "same" else "old"
        )
    with (
        patch.object(py, "run", return_value=json.dumps(versions)) as commands,
        patch.object(py, "verify") as verify,
        patch.object(py, "probe", side_effect=AssertionError("no rebuild")),
    ):
        assert py.setup(target, {})["installed"] == install
        assert sum("install" in c.args[0] for c in commands.call_args_list) == int(
            install
        )
        assert commands.call_count == (0 if hash_state == "same" else 1 + int(install))
        assert verify.call_count == int(install)
        if install:
            command, where, _ = commands.call_args_list[-1].args
            assert command[-1] == str(primary / py.REQUIREMENTS) and where == primary
        assert py.applied(directory, content)
        commands.reset_mock()
        py.setup(target, {})
        commands.assert_not_called()


def check_added_dependency(shared_environment):
    primary, target, directory = shared_environment
    content = (primary / py.REQUIREMENTS).read_bytes()
    (directory / py.APPLIED).write_text(py.hashlib.sha256(content).hexdigest())
    (primary / py.REQUIREMENTS).write_bytes(content + b"new-package==3\n")
    # An older worktree may omit a newly added primary requirement.
    with (
        patch.object(
            py, "run", return_value='{"example":"2","new-package":null}'
        ) as commands,
        patch.object(py, "verify"),
    ):
        assert py.setup(target, {})["installed"]
        assert sum("install" in c.args[0] for c in commands.call_args_list) == 1
        assert py.applied(directory, (primary / py.REQUIREMENTS).read_bytes())
        commands.reset_mock()
        py.setup(target, {})
        commands.assert_not_called()


@pytest.mark.parametrize("local", ["example==1\n", "new-package==3\n"])
def check_worktree_requirement_conflict(shared_environment, local):
    primary, target, directory = shared_environment
    (target / py.REQUIREMENTS).write_text(local, encoding="utf-8")
    (directory / py.APPLIED).write_text(
        py.hashlib.sha256((primary / py.REQUIREMENTS).read_bytes()).hexdigest()
    )
    with patch.object(py, "run") as commands:
        blocked(lambda: py.setup(target, {}), "requirements conflict")
        commands.assert_not_called()


def _sync_failure_run(state, stage, command, root, env):
    if "install" in command:
        state.installed = True
        if stage == "install":
            raise ValueError("pip fixture unavailable")
        return ""
    return json.dumps({"example": "2" if state.installed else "1"})


@pytest.mark.parametrize("stage", ["install", "verify"])
def check_sync_failure_retry(shared_environment, stage):
    primary, target, directory = shared_environment
    marker = directory / py.APPLIED
    marker.write_text("previous")
    run = partial(_sync_failure_run, SimpleNamespace(installed=False), stage)

    with (
        patch.object(py, "run", side_effect=run) as commands,
        patch.object(
            py, "verify", side_effect=ValueError("verification failed")
        ) as verify,
    ):
        with pytest.raises(ValueError) as caught:
            py.setup(target, {})
        assert "example: required 2, installed 1" in str(caught.value)
        assert (
            "pip fixture unavailable" if stage == "install" else "verification failed"
        ) in str(caught.value)
        assert not py.applied(directory, (primary / py.REQUIREMENTS).read_bytes())
        assert marker.read_text() == py.UNVERIFIED
        assert py.shared_ready(directory)
        assert not directory.with_name("python-env.setup-lock").exists()
        verify.side_effect = None
        # Even a failed pip can leave all versions correct; verification is still required.
        assert not py.setup(target, {})["installed"]
        assert verify.call_count == (1 if stage == "install" else 2)
        assert sum("install" in c.args[0] for c in commands.call_args_list) == 1
        assert py.applied(directory, (primary / py.REQUIREMENTS).read_bytes())


def _parallel_dependency_run(state, entered, contending, command, root, env):
    if "install" in command:
        entered.set()
        assert contending.wait(5)
        state.installed = True
        return ""
    return json.dumps({"example": "2" if state.installed else None})


def _contending_sleep(contending, original_sleep, seconds):
    contending.set()
    original_sleep(0.001)


def check_parallel_dependency_sync(shared_environment):
    primary, target, directory = shared_environment
    other = primary / ".worktrees/other"
    requirements = other / py.REQUIREMENTS
    requirements.parent.mkdir(parents=True)
    requirements.write_bytes((target / py.REQUIREMENTS).read_bytes())
    entered, contending = threading.Event(), threading.Event()
    run = partial(
        _parallel_dependency_run, SimpleNamespace(installed=False), entered, contending
    )
    sleep = partial(_contending_sleep, contending, time.sleep)

    with (
        patch.object(py, "run", side_effect=run) as commands,
        patch.object(py, "verify") as verify,
        patch.object(py.time, "sleep", side_effect=sleep),
        ThreadPoolExecutor(max_workers=2) as workers,
    ):
        first = workers.submit(py.setup, target, {})
        assert entered.wait(5)
        second = workers.submit(py.setup, other, {})
        assert first.result(timeout=10)["installed"]
        assert not second.result(timeout=10)["installed"]
        assert sum("install" in c.args[0] for c in commands.call_args_list) == 1
        assert verify.call_count == 1
    assert not directory.with_name("python-env.setup-lock").exists()


def _requirement_code_run(command, root, env):
    output = io.StringIO()
    with redirect_stdout(output):
        exec(command[-1], {})
    return output.getvalue()


def check_requirement_metadata_probe(shared_environment):
    primary, _, directory = shared_environment

    with (
        patch.object(py, "run", side_effect=_requirement_code_run),
        patch.object(importlib.metadata, "version", return_value="1"),
    ):
        assert py.requirement_differences(primary, directory, b"Example==2\n") == [
            "example: required 2, installed 1"
        ]
    with (
        patch.object(py, "run", side_effect=_requirement_code_run),
        patch.object(
            importlib.metadata,
            "version",
            side_effect=importlib.metadata.PackageNotFoundError,
        ),
    ):
        assert py.requirement_differences(primary, directory, b"Example==2\n") == [
            "example: required 2, installed missing"
        ]


def check_runtime_dependency_sync(shared_environment):
    primary, target, directory = shared_environment
    path = directory.parent / "tasks/example.json"
    path.parent.mkdir()
    state = dict(
        task_id="example",
        worktree=str(target),
        python_setup=py.setup_result(directory, False),
    )
    path.write_text(json.dumps(state))
    with (
        patch.object(py.wt, "repository", return_value=(target, None, primary)),
        patch.object(py.wt, "_load", return_value=(primary, None, path, state)),
        patch.object(py, "run", return_value='{"example":"2"}') as commands,
    ):
        assert py.runtime(target)[0] == py.python_path(directory)
        assert commands.call_count == 1
        commands.reset_mock()
        with patch.object(
            py.subprocess, "run", side_effect=AssertionError("no subprocess")
        ):
            assert py.runtime(target)[0] == py.python_path(directory)
        commands.assert_not_called()
        assert py.runtime(primary) is None


def _change_requirements(primary, root, directory):
    (primary / py.REQUIREMENTS).write_text("example==3\n", encoding="utf-8")


def check_changed_requirements_during_sync(shared_environment):
    primary, target, directory = shared_environment

    with (
        patch.object(py, "run", return_value='{"example":null}'),
        patch.object(py, "verify", side_effect=partial(_change_requirements, primary)),
    ):
        blocked(
            lambda: py.setup(target, {}), "requirements changed during synchronization"
        )
    assert (directory / py.APPLIED).read_text() == py.UNVERIFIED


@pytest.mark.parametrize(
    "content", [b"example>=1", b"example==1\nExample==2", b"-r other.txt"]
)
def check_requirement_pins_reject_unsupported(content):
    with pytest.raises(ValueError):
        py.requirement_pins(content)


ROOT = Path(__file__).resolve().parents[4]


def check_worktree_commands_use_current_interpreter(tmp_path, monkeypatch):
    root = tmp_path / "repository"
    root.mkdir()
    (root / ".git").write_text("gitdir: synthetic", encoding="utf-8")
    monkeypatch.delenv("PYTHONHOME", raising=False)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    plan = root / "approved plan's $(ignored).json"
    report = G.preparation_result(root, plan, True)
    cd, invocation = report["nextAction"]["command"].split(" && ", 1)
    assert shlex.split(cd) == ["cd", str(root)]
    argv = shlex.split(invocation)
    index = argv.index(sys.executable)
    assert argv[index + 1:] == [
        "-B",
        str(ROOT / "framework/scripts/deploy_preparation.py"),
        "--repository-root",
        str(root),
        "--run-controller",
        str(plan),
    ]


@pytest.mark.parametrize("defect", ["pythonhome", "path", "repository"])
def check_worktree_command_unknown_environment(tmp_path, monkeypatch, defect):
    root = tmp_path / "repository"
    root.mkdir()
    (root / ".git").write_text("gitdir: synthetic", encoding="utf-8")
    monkeypatch.delenv("PYTHONHOME", raising=False)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    if defect == "pythonhome":
        monkeypatch.setenv("PYTHONHOME", "/other/python")
    elif defect == "path":
        monkeypatch.delenv("PATH")
    else:
        (root / ".git").unlink()
    assert (
        G.preparation_result(root, root / "plan.json", True)["nextAction"]["command"]
        is None
    )


if __name__ == "__main__":
    from support.pytest_cli import run

    raise SystemExit(run(__file__))
