import sqlite3
from contextlib import contextmanager

from .connection import ConflictError, PersistenceError


@contextmanager
def transaction(connection, *, immediate=False):
    """Own one transaction. Let any error escape this block to roll it back."""
    if connection.in_transaction:
        raise PersistenceError("The caller already owns a transaction")
    try:
        connection.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
        yield connection
        connection.commit()
    except BaseException as exc:
        connection.rollback()
        if isinstance(exc, sqlite3.IntegrityError):
            raise ConflictError("SQLite constraint rejected the transaction") from exc
        if isinstance(exc, sqlite3.Error):
            raise PersistenceError("SQLite transaction failed") from exc
        raise
