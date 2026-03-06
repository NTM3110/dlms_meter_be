import os
import subprocess
import sys
import signal
import socket
import time
from typing import Mapping, Sequence
from dataclasses import dataclass

from app.db import Base, engine

# -------------------------------------------------------------------
# DB INIT
# -------------------------------------------------------------------

def init_db():
    Base.metadata.create_all(engine)

# -------------------------------------------------------------------
# SERVER & BACKGROUND SERVICES
# -------------------------------------------------------------------

@dataclass(frozen=True)
class Cmd:
    uvicorn: tuple[str, ...]
    celery: tuple[str, ...]
    celery_beat: tuple[str, ...]

def _env() -> dict[str, str]:
    env = os.environ.copy()
    repo_root = os.path.dirname(os.path.abspath(__file__))
    # Ensure current directory is in PYTHONPATH
    env["PYTHONPATH"] = repo_root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    return env

def _port_available(host: str, port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        try:
            s.close()
        except Exception:
            pass

def _start(cmd: Sequence[str], env: Mapping[str, str]) -> subprocess.Popen:
    return subprocess.Popen(tuple(cmd), env=dict(env), start_new_session=True)

def _send_pg(proc: subprocess.Popen, sig: int) -> None:
    if proc.poll() is not None:
        return
    if os.name != "posix":
        try:
            proc.send_signal(sig)
        except ProcessLookupError:
            pass
        return
    try:
        os.killpg(proc.pid, sig)
    except ProcessLookupError:
        pass

def _kill_pg(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    _send_pg(proc, signal.SIGKILL)

def _stop(proc: subprocess.Popen, *, term_timeout_s: float, kill_timeout_s: float) -> None:
    if proc.poll() is not None:
        return

    _send_pg(proc, signal.SIGTERM)

    term_deadline = time.monotonic() + term_timeout_s
    while time.monotonic() < term_deadline:
        if proc.poll() is not None:
            return
        time.sleep(0.05)

    _kill_pg(proc)

    kill_deadline = time.monotonic() + kill_timeout_s
    while time.monotonic() < kill_deadline:
        if proc.poll() is not None:
            return
        time.sleep(0.05)


def start_server() -> int:
    env = _env()

    host = "0.0.0.0"
    port = 8000
    if not _port_available(host, port):
        sys.stderr.write(f"ERROR: Port {port} is already in use on {host}\n")
        return 1

    cmd = Cmd(
        uvicorn=(sys.executable, "-m", "uvicorn", "main:app", "--host", host, "--port", str(port), "--reload"),
        celery=(
            sys.executable,
            "-m",
            "celery",
            "-A",
            "service.tasks.celery_app",
            "worker",
            "--loglevel=INFO",
            "--pool=solo",
            "--concurrency=1"
        ),
        celery_beat=(
            sys.executable,
            "-m",
            "celery",
            "-A",
            "service.tasks.celery_app",
            "beat",
            "--loglevel=INFO"
        ),
    )


    uvicorn_p = _start(cmd.uvicorn, env)

    time.sleep(0.3)
    if uvicorn_p.poll() is not None:
        return 1

    celery_p = _start(cmd.celery, env)
    celery_beat_p = _start(cmd.celery_beat, env)
    
    def _shutdown(exit_code: int) -> None:
        _stop(celery_beat_p, term_timeout_s=5.0, kill_timeout_s=2.0)
        _stop(celery_p, term_timeout_s=5.0, kill_timeout_s=2.0)
        _stop(uvicorn_p, term_timeout_s=2.0, kill_timeout_s=2.0)
        sys.exit(exit_code)

    def _handle(_sig: int, _frame: object) -> None:
        _shutdown(0)

    signal.signal(signal.SIGINT, _handle)
    signal.signal(signal.SIGTERM, _handle)

    while True:
        uvicorn_rc = uvicorn_p.poll()
        celery_rc = celery_p.poll()
        celery_beat_rc = celery_beat_p.poll()

        if uvicorn_rc is not None:
            _shutdown(uvicorn_rc if uvicorn_rc != 0 else 1)

        if celery_rc is not None:
            _shutdown(celery_rc if celery_rc != 0 else 1)
            
        if celery_beat_rc is not None:
            _shutdown(celery_beat_rc if celery_beat_rc != 0 else 1)

        time.sleep(0.1)


# -------------------------------------------------------------------
# ENTRYPOINT
# -------------------------------------------------------------------

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python run.py serve")
        sys.exit(1)

    cmd_arg = sys.argv[1]

    if cmd_arg == "serve":
        print("Initializing database (safe to re-run)...")
        init_db()
        sys.exit(start_server())

    else:
        print(f"Unknown command: {cmd_arg}")
        sys.exit(1)
