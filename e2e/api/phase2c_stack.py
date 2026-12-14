"""Start isolated development services for phase 2c smokes.

Uses a temporary PostgreSQL 16 container, per-service interpreters from
PHASE2C_VENVS/<service>/bin/python (or the invoking interpreter), and
loopback sockets. All databases, private uploads and logs belong to one run.
"""
import base64
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack, contextmanager
from urllib.request import urlopen


SERVICES = ("auth", "catalog", "orders", "vendor", "payments", "notifications")
ROOT = Path(__file__).resolve().parents[2]


def python(service):
    venvs = os.environ.get("PHASE2C_VENVS")
    return str(Path(venvs) / service / "bin/python") if venvs else sys.executable


def stop(process):
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


@contextmanager
def development_stack(*, creators=False):
    services = SERVICES + (("creator",) if creators else ())
    with ExitStack() as cleanup:
        work = Path(cleanup.enter_context(tempfile.TemporaryDirectory(prefix="shop-2c-")))
        name = "shop-2c-" + secrets.token_hex(8)
        password = secrets.token_hex(24)
        docker = ["docker", "exec", name]
        subprocess.run(["docker", "run", "--rm", "-d", "--name", name,
                        "--tmpfs", "/var/lib/postgresql/data",
                        "-p", "127.0.0.1::5432", "-e", "POSTGRES_PASSWORD", "postgres:16-alpine"],
                       env={**os.environ, "POSTGRES_PASSWORD": password}, check=True, stdout=subprocess.DEVNULL)
        cleanup.callback(subprocess.run, ["docker", "rm", "-f", name], check=True, stdout=subprocess.DEVNULL)
        port = subprocess.check_output(["docker", "port", name, "5432/tcp"], text=True).strip().split(":")[-1]
        for _ in range(120):
            if subprocess.run(docker + ["pg_isready", "-h", "127.0.0.1", "-U", "postgres"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                break
            time.sleep(.25)
        else:
            raise RuntimeError("PostgreSQL startup timed out")

        listeners, urls = {}, {}
        for service in services:
            sock = cleanup.enter_context(socket.socket())
            sock.bind(("127.0.0.1", 0))
            sock.listen()
            listeners[service] = sock
            urls[service] = f"http://127.0.0.1:{sock.getsockname()[1]}"
        # Start from an allowlist so a real mail/SMS/gateway credential can never enter the fixture.
        env = {k: os.environ[k] for k in ("PATH", "LANG", "LD_LIBRARY_PATH") if k in os.environ}
        env.update({k.upper() + "_SERVICE_URL": v for k, v in urls.items()})
        # This smoke reuses the pre-split seller journey against one disposable
        # Auth process. Keep that compatibility stack explicit; the dedicated
        # four-realm runtime suite exercises /vendor/register on seller-auth.
        env["AUTH_REALM"] = "legacy"
        env.update(OTP_PEPPER=secrets.token_hex(32), JWT_SECRET=secrets.token_hex(32), INTERNAL_API_TOKEN=secrets.token_hex(32),
                   B2B_DATA_KEY=base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
                   VENDOR_EVENTS_URL=urls["vendor"]+"/internal/events",
                   B2B_DOC_TYPES_JSON='[{"code":"license","label_fa":"Ù…Ø¬ÙˆØ²"}]',
                   B2B_BUSINESS_TYPES_JSON='[{"code":"shop","label_fa":"ÙØ±ÙˆØ´Ú¯Ø§Ù‡"}]',
                   B2B_MEDIA_DIR=str(work/"b2b"), MEDIA_ROOT=str(work/"catalog"), VENDOR_MEDIA_DIR=str(work/"vendor"),
                   FEATURE_CREATORS=str(creators).lower(), MEDIA_LOCAL_DIR=str(work/"creator-media"), FEATURE_WHOLESALE="true", B2B_DOC_MAX_MB="1", PHONE_SIGNUP_MODE="on", VENDOR_PHONE_SIGNUP_MODE="on",
                   SMS_PROVIDER="devlog", MAIL_PROVIDER="devlog", OTP_DEV_ECHO="1",
                   OTP_DEV_ECHO_ALLOWLIST="+989121230001,+989121230002,09121230001,09121230002,*@smoke.test,portfolio@example.com",
                   PAYMENT_GATEWAY="fake", PAYABLE_AFTER_DAYS="0", SELLER_SCORE_MIN_ORDERS="2",
                   LEDGER_AUTO="false", RECON_AUTO="false", QUOTE_SWEEP_IN_API="false")
        per_service = {}
        for service in services:
            subprocess.run(docker + ["createdb", "-U", "postgres", service], check=True)
            cwd = ROOT/"services"/service
            service_env = {**env, "DATABASE_URL": f"postgresql+psycopg://postgres:{password}@127.0.0.1:{port}/{service}"}
            per_service[service] = service_env
            log = cleanup.enter_context((work/(service+".log")).open("w+"))
            result = subprocess.run([python(service), "-m", "alembic", "upgrade", "head"],
                                    cwd=cwd, env=service_env, stdout=log, stderr=log)
            if result.returncode:
                log.seek(0)
                message = log.read().replace(password, "[redacted]").splitlines()
                raise RuntimeError(f"{service} migration failed: " + "\n".join(message[-4:]))
            fd = listeners[service].fileno()
            process = subprocess.Popen([python(service), "-m", "uvicorn", "app.main:app", "--fd", str(fd)],
                                       cwd=cwd, env=service_env, pass_fds=(fd,), stdout=log, stderr=log)
            cleanup.callback(stop, process)
            for _ in range(100):
                if process.poll() is not None:
                    log.seek(0)
                    raise RuntimeError(f"{service} startup failed: " + log.read().splitlines()[-1].replace(password,"[redacted]"))
                try:
                    with urlopen(urls[service]+"/health", timeout=.2):
                        break
                except OSError:
                    time.sleep(.1)
            else:
                raise RuntimeError(service+" failed to become ready")
        yield urls, env, docker, per_service

