import os
import sqlite3
from contextlib import contextmanager


class PersistenceError(Exception):
    """Database operation failed."""


class ConflictError(PersistenceError):
    """A database constraint rejected the operation."""


class ScopeError(PersistenceError):
    """The requested resource is missing or outside the supplied scope."""


@contextmanager
def connect(path=None, *, uri=False):
    """Open a configured file or explicit :memory: database."""
    path = path if path is not None else os.environ.get("PATHPILOT_DB_PATH")
    if not path:
        raise ValueError("Set PATHPILOT_DB_PATH or supply a database path")
    try:
        connection = sqlite3.connect(path, uri=uri)
    except sqlite3.Error as exc:
        raise PersistenceError("Unable to open SQLite database") from exc
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        if connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise PersistenceError("SQLite foreign keys are required")
        yield connection
    except sqlite3.IntegrityError as exc:
        raise ConflictError("SQLite constraint rejected the operation") from exc
    except sqlite3.Error as exc:
        raise PersistenceError("SQLite connection operation failed") from exc
    finally:
        connection.close()
