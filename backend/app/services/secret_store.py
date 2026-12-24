import keyring
from keyring.backend import KeyringBackend

_SERVICE_NAME = "ApplyPilot"
_SYSTEM_BACKENDS = {
    "keyring.backends.windows",
    "keyring.backends.macos",
    "keyring.backends.secretservice",
    "keyring.backends.kwallet",
}


def _secure_backend() -> KeyringBackend:
    backend = keyring.get_keyring()
    module = type(backend).__module__.lower()
    if backend.priority <= 0 or module not in _SYSTEM_BACKENDS:
        raise RuntimeError("No secure operating-system credential store is available")
    return backend


def save_secret(name: str, value: str) -> None:
    _secure_backend()
    keyring.set_password(_SERVICE_NAME, name, value)


def read_secret(name: str) -> str | None:
    _secure_backend()
    return keyring.get_password(_SERVICE_NAME, name)


def remove_secret(name: str) -> None:
    _secure_backend()
    try:
        keyring.delete_password(_SERVICE_NAME, name)
    except keyring.errors.PasswordDeleteError:
        pass
