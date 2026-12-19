import os
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

# PostgreSQL in the cluster (see k8s/), SQLite for local runs and tests.
URL = os.environ.get('DATABASE_URL', 'sqlite:///./todo.db')
engine = create_engine(URL, connect_args={'check_same_thread': False} if URL.startswith('sqlite') else {})
Session = sessionmaker(engine)


class Base(DeclarativeBase):
    pass


def get_session():
    with Session() as session:
        yield session
