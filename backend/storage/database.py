import sqlite3
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def connect(path: Path, *, read_only: bool = False, rows: bool = False):
    database = path.as_uri() + "?mode=ro" if read_only else path
    connection = sqlite3.connect(database, uri=read_only)
    if rows:
        connection.row_factory = sqlite3.Row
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
    migrate_ingestion(path)
    migrate_experiments(path)
    migrate_agent_traces(path)
    with connect(path) as database:
        database.execute("BEGIN IMMEDIATE")
        for table in ("messages", "experiment_runs"):
            if "missing_citations" not in {row[1] for row in database.execute(f"PRAGMA table_info({table})")}:
                database.execute(f"ALTER TABLE {table} ADD COLUMN missing_citations INTEGER "
                                 "CHECK (missing_citations IN (0,1))")
    return path


def migrate_ingestion(path: Path):
    # Rebuilding the document type constraint requires disabling FK enforcement
    # on this connection only, then checking all references before committing.
    with connect(path) as database:
        database.execute("PRAGMA foreign_keys = OFF")
        statements = Path(__file__).with_name("phase_2.sql").read_text(encoding="utf-8")
        database.execute("BEGIN IMMEDIATE")
        if database.execute("PRAGMA user_version").fetchone()[0] >= 2:
            return
        for statement in statements.split(";"):
            if statement.strip():
                database.execute(statement)
        if database.execute("PRAGMA foreign_key_check").fetchone():
            raise sqlite3.IntegrityError("Ingestion schema migration would break a foreign key")
        database.execute("PRAGMA user_version = 2")


def migrate_experiments(path: Path):
    with connect(path) as database:
        database.execute("BEGIN IMMEDIATE")
        if database.execute("PRAGMA user_version").fetchone()[0] >= 5:
            return
        statements = Path(__file__).with_name("phase_5.sql").read_text(encoding="utf-8")
        for statement in statements.split(";"):
            if statement.strip():
                database.execute(statement)
        if database.execute("PRAGMA foreign_key_check").fetchone():
            raise sqlite3.IntegrityError("Experiment schema migration would break a foreign key")
        database.execute("PRAGMA user_version = 5")


def migrate_agent_traces(path: Path):
    with connect(path) as database:
        database.execute("BEGIN IMMEDIATE")
        if "agent_trace" not in {row[1] for row in database.execute("PRAGMA table_info(messages)")}:
            database.execute("ALTER TABLE messages ADD COLUMN agent_trace TEXT")
