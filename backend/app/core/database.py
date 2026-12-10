import atexit

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session as ORMSession
from sqlalchemy.orm import sessionmaker

from . import config as config_module

try:
    from sqlalchemy.orm import DeclarativeBase
except ImportError:
    from sqlalchemy.orm import declarative_base

    Base = declarative_base()
else:

    class Base(DeclarativeBase):
        pass


_engine = None
_SessionFactory = None


def get_database_url():
    return f"sqlite:///{config_module.settings.db_path}"


def _enable_sqlite_pragmas(dbapi_connection, _connection_record):
    # SQLite ignores foreign keys unless enabled per connection.
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def init_engine():
    global _engine, _SessionFactory
    if _engine is None:
        _engine = create_engine(get_database_url(), connect_args={"check_same_thread": False})
        if _engine.dialect.name == "sqlite":
            event.listen(_engine, "connect", _enable_sqlite_pragmas)
        _SessionFactory = sessionmaker(bind=_engine, autocommit=False, autoflush=False, class_=ORMSession)
    return _SessionFactory


def reset_engine():
    global _engine, _SessionFactory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionFactory = None


def _shutdown_engine():
    global _engine
    if _engine is not None:
        _engine.dispose()
        _engine = None


atexit.register(_shutdown_engine)


def get_engine():
    init_engine()
    return _engine


def SessionLocal():
    return init_engine()()


def init_database():
    from .. import models
    Base.metadata.create_all(bind=get_engine())


def get_db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
