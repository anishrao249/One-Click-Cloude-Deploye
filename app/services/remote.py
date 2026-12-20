"""SSH / SFTP to the EC2 instance with the user's .pem key (Paramiko).

Host keys use trust-on-first-use: the key seen on the first connection is stored on the environment and must
match on every later connection.
"""
from __future__ import annotations

import socket
import time
from typing import Callable

import paramiko


class RemoteError(Exception):
    pass


class _TrustOnFirstUse(paramiko.MissingHostKeyPolicy):
    def __init__(self, expected: str | None):
        self.expected = expected
        self.seen: str | None = None

    def missing_host_key(self, client, hostname, key):
        fingerprint = f"{key.get_name()} {key.get_base64()}"
        if self.expected and fingerprint != self.expected:
            raise RemoteError(f"SSH host key for {hostname} changed — refusing to connect (possible MITM).")
        self.seen = fingerprint


class RemoteHost:
    def __init__(self, host: str, user: str, pem_path: str, expected_host_key: str | None = None, port: int = 22):
        self.host, self.user, self.pem_path, self.port = host, user, pem_path, port
        self._policy = _TrustOnFirstUse(expected_host_key)
        self._client: paramiko.SSHClient | None = None

    @property
    def host_key(self) -> str | None:
        return self._policy.seen or self._policy.expected

    def connect(self, total_timeout: int = 300, on_retry: Callable[[str], None] | None = None) -> None:
        try:
            pkey = paramiko.PKey.from_path(self.pem_path)
        except (OSError, paramiko.SSHException) as exc:
            raise RemoteError(f"Cannot load the PEM key: {exc}") from exc
        deadline = time.monotonic() + total_timeout
        attempt = 0
        while True:
            attempt += 1
            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(self._policy)
            try:
                client.connect(self.host, port=self.port, username=self.user, pkey=pkey, timeout=15,
                               banner_timeout=30, auth_timeout=30, allow_agent=False, look_for_keys=False)
                client.get_transport().set_keepalive(30)
                self._client = client
                return
            except RemoteError:
                client.close()
                raise
            except (paramiko.SSHException, socket.error, OSError, EOFError) as exc:
                client.close()
                # Right after boot, sshd may refuse connections or authorized_keys may not be written yet.
                if time.monotonic() >= deadline:
                    raise RemoteError(f"Could not SSH to {self.user}@{self.host}:{self.port} after "
                                      f"{attempt} attempts: {exc}") from exc
                if on_retry:
                    on_retry(f"SSH not ready yet ({type(exc).__name__}); retrying in 10s…")
                time.sleep(10)

    def _transport(self) -> paramiko.Transport:
        if not self._client or not self._client.get_transport() or not self._client.get_transport().is_active():
            raise RemoteError("SSH connection is not open.")
        return self._client.get_transport()

    def run(self, command: str, on_line: Callable[[str], None] | None = None, timeout: int = 1800) -> int:
        """Run a command, streaming combined stdout/stderr line by line. Returns the exit status."""
        chan = self._transport().open_session()
        chan.set_combine_stderr(True)
        chan.exec_command(command)
        deadline = time.monotonic() + timeout
        buffer = b""

        def emit(raw: bytes):
            if on_line:
                on_line(raw.decode("utf-8", errors="replace").rstrip("\r"))

        while True:
            if chan.recv_ready():
                buffer += chan.recv(65536)
                *lines, buffer = buffer.split(b"\n")
                for line in lines:
                    emit(line)
                continue
            if chan.exit_status_ready():
                while chan.recv_ready():
                    buffer += chan.recv(65536)
                break
            if time.monotonic() > deadline:
                chan.close()
                raise RemoteError(f"Remote command timed out after {timeout}s.")
            time.sleep(0.1)
        for line in buffer.split(b"\n"):
            if line:
                emit(line)
        return chan.recv_exit_status()

    def run_checked(self, command: str, on_line=None, timeout: int = 1800, what: str = "Remote command") -> None:
        status = self.run(command, on_line=on_line, timeout=timeout)
        if status != 0:
            raise RemoteError(f"{what} failed with exit code {status}.")

    def put_file(self, local_path: str, remote_path: str, on_progress: Callable[[int, int], None] | None = None):
        with self._client.open_sftp() as sftp:
            sftp.put(local_path, remote_path, callback=on_progress)

    def put_text(self, content: str, remote_path: str, mode: int = 0o600) -> None:
        with self._client.open_sftp() as sftp:
            with sftp.open(remote_path, "w") as fh:
                fh.write(content)
            sftp.chmod(remote_path, mode)

    def close(self) -> None:
        if self._client:
            self._client.close()
            self._client = None
