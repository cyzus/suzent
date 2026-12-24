"""``pygit2``, importable on machines without system certificates.

pygit2 hands the system's CA certificates to OpenSSL as it is imported and
raises when there are none, as in a slim container. That would keep the whole
backend from starting, so there the import is given certifi's instead.

Import it from here: ``from suzent.libgit2 import pygit2``.
"""

import os
import ssl

import certifi

_CERT_FILE_ENV = "SSL_CERT_FILE"

_system = ssl.get_default_verify_paths()
if _system.cafile or _system.capath:
    import pygit2
else:
    # Only for the import: the agent's own commands must not inherit it.
    _previous = os.environ.get(_CERT_FILE_ENV)
    os.environ[_CERT_FILE_ENV] = certifi.where()
    try:
        import pygit2
    finally:
        if _previous is None:
            del os.environ[_CERT_FILE_ENV]
        else:
            os.environ[_CERT_FILE_ENV] = _previous

__all__ = ["pygit2"]
