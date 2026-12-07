"""A self-signed certificate for serving over HTTPS, made with the ``openssl`` command.

Browsers give a page the microphone only over HTTPS or on localhost. For a server reached by
its own address or name, ``--https-self-signed`` makes a certificate and key in the settings
folder and keeps them for the next start, so the browser's warning has to be accepted once.
A certificate from an authority the devices already trust is better where there is one:
``--https-cert`` and ``--https-key`` take it.
"""

from __future__ import annotations

import ipaddress
import logging
import os
import shutil
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)

DAYS = 397  # a little over a year; browsers turn away certificates that run for much longer
CERT, KEY, NAMES = "cert.pem", "key.pem", "names.txt"


class TlsError(RuntimeError):
    """The certificate couldn't be made or used; the message says what to do instead."""


def subject_names(names: list[str]) -> str:
    """The names and addresses a certificate is to answer for, as openssl's subjectAltName."""
    parts = []
    for name in dict.fromkeys(n.strip() for n in names if n and n.strip()):
        try:
            parts.append(f"IP:{ipaddress.ip_address(name)}")
        except ValueError:
            parts.append(f"DNS:{name}")
    return ",".join(parts)


def self_signed(folder: Path, names: list[str]) -> tuple[Path, Path]:
    """The certificate and key in ``folder``, made first if they are missing, about to run out,
    or were made for other names than ``names`` (the machine's addresses change with its network)."""
    cert, key, record = folder / CERT, folder / KEY, folder / NAMES
    wanted = subject_names(names)
    if not wanted:
        raise TlsError("no name or address to make a certificate for")
    openssl = shutil.which("openssl")
    if cert.is_file() and key.is_file() and record.is_file() and record.read_text(encoding="utf-8").strip() == wanted:
        if openssl is None or _run([openssl, "x509", "-checkend", "86400", "-noout", "-in", str(cert)]).returncode == 0:
            return cert, key
    if openssl is None:
        raise TlsError("the openssl command isn't installed, so no certificate can be made here: "
                       "install it, or give a certificate and key with --https-cert and --https-key")
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    made = _run([
        openssl, "req", "-x509", "-newkey", "rsa:2048", "-sha256", "-nodes", "-days", str(DAYS),
        "-subj", f"/CN={names[0]}", "-addext", f"subjectAltName={wanted}",
        "-addext", "basicConstraints=critical,CA:FALSE", "-addext", "extendedKeyUsage=serverAuth",
        "-keyout", str(key), "-out", str(cert),
    ])
    if made.returncode != 0 or not cert.is_file() or not key.is_file():
        said = (made.stderr or made.stdout or "").strip().splitlines()
        raise TlsError(f"openssl couldn't make a certificate: {said[-1] if said else 'it gave no reason'}")
    os.chmod(key, 0o600)
    record.write_text(wanted + "\n", encoding="utf-8")
    log.info("Made a self-signed certificate for %s in %s", wanted, folder)
    return cert, key


def _run(command: list[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        raise TlsError(f"couldn't run openssl: {e}") from e
