import sqlite3
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def connect(path: Path, *, read_only: bool = False):
    database = path.as_uri() + "?mode=ro" if read_only else path
    connection = sqlite3.connect(database, uri=read_only)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            yield connection
    finally:
        connection.close()


def initialize(data_dir: Path) -> Path:
    for folder in ("original", "parsed"):
        (data_dir / folder).mkdir(parents=True, exist_ok=True)
    path = data_dir / "app.db"
    with connect(path) as connection:
        connection.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
    return path
