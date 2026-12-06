"""Run backend integration tests against a private, temporary PostgreSQL cluster."""

import argparse
import os
import secrets
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "--bin", type=Path, required=True, help="PostgreSQL binary directory"
)
args = parser.parse_args()
with tempfile.TemporaryDirectory(prefix="bidsure-pg-") as scratch:
    temp = Path(scratch)
    password = secrets.token_hex(24)
    pwfile = temp / "bootstrap-password"
    pwfile.write_text(password, encoding="ascii")
    cluster = temp / "cluster"

    def pg(tool, *parts):
        subprocess.run([str(args.bin / tool), *map(str, parts)], check=True)

    pg(
        "initdb",
        "-D",
        cluster,
        "-U",
        "bidsure_qa",
        "-A",
        "scram-sha-256",
        "--pwfile",
        pwfile,
        "--encoding",
        "UTF8",
        "--locale=C",
        "--no-sync",
    )
    pwfile.unlink()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    pg(
        "pg_ctl",
        "-D",
        cluster,
        "-l",
        temp / "server.log",
        "-o",
        f"-h 127.0.0.1 -p {port}",
        "-w",
        "start",
    )
    try:
        url = f"postgresql+psycopg://bidsure_qa:{password}@127.0.0.1:{port}/postgres"
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q"],
            cwd=root / "backend",
            env={**os.environ, "BIDSURE_TEST_DATABASE": url},
        )
    finally:
        pg("pg_ctl", "-D", cluster, "-m", "fast", "-w", "stop")
sys.exit(result.returncode)
