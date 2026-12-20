"""Validates the .pem file of an EC2 key pair and checks it matches the key pair registered in AWS."""
import base64
import hashlib
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, rsa


class PemError(Exception):
    pass


def load_private_key(path: str):
    p = Path(path).expanduser()
    if not p.is_absolute():
        raise PemError("Use the absolute path of the .pem file.")
    if not p.is_file():
        raise PemError(f"PEM file not found at {p}.")
    if p.stat().st_size > 64 * 1024:
        raise PemError("This file is too large to be an SSH private key.")
    data = p.read_bytes()
    try:
        return serialization.load_pem_private_key(data, password=None)
    except TypeError as exc:
        raise PemError("The key is protected by a passphrase, which is not supported yet.") from exc
    except ValueError:
        pass
    try:
        return serialization.load_ssh_private_key(data, password=None)
    except TypeError as exc:
        raise PemError("The key is protected by a passphrase, which is not supported yet.") from exc
    except ValueError as exc:
        raise PemError("The file is not a valid RSA or ED25519 private key.") from exc


def _colon(hexdigest: str) -> str:
    return ":".join(hexdigest[i:i + 2] for i in range(0, len(hexdigest), 2))


def aws_fingerprints(key) -> set[str]:
    """All fingerprints AWS may report for this key (created-by-AWS vs imported, RSA vs ED25519)."""
    fps: set[str] = set()
    if isinstance(key, rsa.RSAPrivateKey):
        der_private = key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption())
        fps.add(_colon(hashlib.sha1(der_private, usedforsecurity=False).hexdigest()))
        der_public = key.public_key().public_bytes(serialization.Encoding.DER,
                                                   serialization.PublicFormat.SubjectPublicKeyInfo)
        fps.add(_colon(hashlib.md5(der_public, usedforsecurity=False).hexdigest()))
    elif isinstance(key, ed25519.Ed25519PrivateKey):
        openssh = key.public_key().public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
        blob = base64.b64decode(openssh.split()[1])
        fps.add(base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("="))
    else:
        raise PemError("Only RSA and ED25519 keys are supported by EC2.")
    return fps


def matches_aws_fingerprint(key, aws_fingerprint: str) -> bool:
    fp = (aws_fingerprint or "").strip()
    fp = fp.removeprefix("SHA256:").rstrip("=")
    candidates = aws_fingerprints(key)
    return fp in candidates or fp.lower() in candidates
