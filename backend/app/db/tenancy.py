"""Apply the server-authorized organization to one database transaction."""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

import psycopg
from psycopg.pq import TransactionStatus


@contextmanager
def organization_transaction(
    conn: psycopg.Connection, organization_id: UUID
) -> Iterator[psycopg.Connection]:
    """Use a trusted organization UUID on an idle runtime connection."""
    if not conn.autocommit or conn.info.transaction_status != TransactionStatus.IDLE:
        raise ValueError("Organization context requires an idle autocommit connection")

    with conn.transaction():
        conn.execute(
            "SELECT pg_catalog.set_config('tenderguard.organization_id', %s, true)",
            (str(organization_id),),
        )
        yield conn
