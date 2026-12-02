"""Certificado HTTPS público para una IP privada (Lancert + Let's Encrypt).

El celular sólo permite la cámara en un contexto seguro y no confía en
certificados propios sin instalar una CA. Lancert asigna un nombre público
(``algo.lancert.dev``) que resuelve a la IP privada y emite un certificado de
Let's Encrypt para ese nombre. Así el QR abre por HTTPS sin instalar nada.

Si Lancert no está disponible (sin internet o sin el binario), el relay cae al
certificado local de :mod:`platform_compat`.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

LANCERT_NAME = "lancert.exe" if sys.platform == "win32" else "lancert"


def find_lancert() -> str | None:
    """Busca lancert junto al servidor, en el bundle, ~/.local/bin o PATH."""
    bases = [Path(sys.executable).resolve().parent]
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        bases.append(Path(bundle))
    bases.append(Path(__file__).resolve().parent)
    bases.append(Path.home() / ".local" / "bin")
    for base in bases:
        candidate = base / LANCERT_NAME
        if candidate.is_file():
            return str(candidate)
    return shutil.which(LANCERT_NAME)


def _days_left(cert_path: Path) -> int | None:
    try:
        from cryptography import x509
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        expiry = getattr(cert, "not_valid_after_utc", None)
        if expiry is None:
            expiry = cert.not_valid_after.replace(tzinfo=timezone.utc)
        return (expiry - datetime.now(timezone.utc)).days
    except (OSError, ValueError, ImportError):
        return None


def list_certs(lancert: str | None = None) -> list[dict]:
    """Devuelve los certificados gestionados: host, ip, cert, key, días."""
    exe = lancert or find_lancert()
    if not exe:
        return []
    try:
        proc = subprocess.run(
            [exe, "list"], capture_output=True, text=True, timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return []
    certs = []
    for line in proc.stdout.splitlines():
        # La ruta puede tener espacios (p. ej. C:\Users\John Doe\...): se toma
        # todo lo que sigue a «in N days».
        match = re.match(
            r"^(\S+\.lancert\.dev)\s+(\S+)\s+in\s+(\d+)\s+days\s+(.+?)\s*$",
            line,
        )
        if not match:
            continue
        host, ip, cert = match.group(1), match.group(2), match.group(4)
        cert_path = Path(cert)
        key_path = cert_path.with_name("privkey.pem")
        if not key_path.is_file():
            continue
        days = _days_left(cert_path)
        certs.append({
            "host": host,
            "ip": ip,
            "cert": str(cert_path),
            "key": str(key_path),
            "days": days,
        })
    return certs


def _parse_issued(output: str) -> dict | None:
    host = cert = key = ""
    for line in output.splitlines():
        line = line.strip()
        if line.startswith("Hostname:"):
            host = line.split(":", 1)[1].strip()
        elif line.startswith("Certificate:"):
            cert = line.split(":", 1)[1].strip()
        elif line.startswith("Private key:"):
            key = line.split(":", 1)[1].strip()
    if not (host and cert and key):
        return None
    cert_path = Path(cert)
    if not cert_path.is_file() or not Path(key).is_file():
        return None
    return {
        "host": host,
        "cert": str(cert_path),
        "key": str(key),
        "days": _days_left(cert_path),
        "ip": "",
    }


def ensure_public_cert(lan_ip: str, issue: bool = True) -> dict | None:
    """Devuelve un certificado válido para ``lan_ip``, emitiéndolo si hace falta.

    Reutiliza el certificado existente mientras le queden más de 30 días; si
    está por vencer ejecuta ``lancert renew``. Con ``issue=False`` nunca crea
    uno nuevo (útil para ``--check``).
    """
    exe = find_lancert()
    if not exe:
        return None
    certs = list_certs(exe)
    valid = [c for c in certs
             if c["ip"] == lan_ip and (c["days"] is None or c["days"] > 30)]
    if valid:
        return max(valid, key=lambda c: c["days"] if c["days"] is not None else 0)
    if not issue:
        # Hoy estamos en otra red (por ejemplo, datos del celular), pero el
        # certificado de casa sigue vigente y el nombre público resuelve allí.
        # Se usa igual para no perder HTTPS ni la cámara en vivo.
        valid = [c for c in certs if c["days"] is None or c["days"] > 30]
        if valid:
            return max(valid, key=lambda c: c["days"] if c["days"] is not None else 0)
        return None

    # Hay uno para esta IP pero está por vencer: intenta renovarlo primero.
    if any(c["ip"] == lan_ip for c in certs):
        try:
            subprocess.run(
                [exe, "--accept-terms", "renew"],
                capture_output=True, text=True, timeout=180,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.SubprocessError):
            pass
        valid = [c for c in list_certs(exe)
                 if c["ip"] == lan_ip and (c["days"] is None or c["days"] > 30)]
        if valid:
            return max(valid, key=lambda c: c["days"] if c["days"] is not None else 0)

    try:
        proc = subprocess.run(
            [exe, "--accept-terms", lan_ip],
            capture_output=True, text=True, timeout=180,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    issued = _parse_issued(proc.stdout + proc.stderr)
    if issued:
        issued["ip"] = lan_ip
    return issued
