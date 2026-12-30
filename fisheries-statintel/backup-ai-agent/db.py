import os
from psycopg_pool import ConnectionPool
pool = ConnectionPool(conninfo=os.environ["DATABASE_URL"], min_size=1, max_size=5, open=True)
def q(sql, params=()):
    with pool.connection() as c:
        with c.cursor() as cur:
            cur.execute(sql, params)
            try: return cur.fetchall()
            except Exception: return []
def x(sql, params=()):
    with pool.connection() as c:
        with c.cursor() as cur: cur.execute(sql, params)


from contextlib import contextmanager

@contextmanager
def transaction():
    with pool.connection() as conn:
        yield conn
