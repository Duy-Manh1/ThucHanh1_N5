from contextlib import contextmanager

import pyodbc

from config import conn_str


class _Transaction:
    def __init__(self, cursor):
        self.cursor = cursor

    def query(self, sql, params=()):
        self.cursor.execute(sql, *(params or ()))
        # SQL Server can return intermediate results before a SELECT.
        while self.cursor.description is None and self.cursor.nextset():
            pass
        if self.cursor.description is None:
            return [], []
        columns = [column[0] for column in self.cursor.description]
        return columns, [list(row) for row in self.cursor.fetchall()]

    def execute(self, sql, params=()):
        self.cursor.execute(sql, *(params or ()))
        return self.cursor.rowcount

    def execute_batches(self, batches):
        for sql, params in batches:
            if params:
                self.cursor.executemany(sql, params)

    def scalar(self, sql, params=()):
        rows = self.query(sql, params)[1]
        return rows[0][0] if rows else None


@contextmanager
def transaction():
    connection = pyodbc.connect(conn_str())
    try:
        yield _Transaction(connection.cursor())
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def query(sql, params=()):
    with transaction() as database:
        return database.query(sql, params)


def execute(sql, params=()):
    with transaction() as database:
        return database.execute(sql, params)


def execute_batches(batches):
    with transaction() as database:
        database.execute_batches(batches)


def scalar(sql, params=()):
    rows = query(sql, params)[1]
    return rows[0][0] if rows else None
