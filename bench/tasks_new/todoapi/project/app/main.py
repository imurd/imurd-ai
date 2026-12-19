from fastapi import Depends, FastAPI
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db import Base, engine, get_session
from app.models import Todo

app = FastAPI(title='Todo')
Base.metadata.create_all(engine)


class TodoIn(BaseModel):
    title: str


class TodoOut(BaseModel):
    id: int
    title: str
    done: bool


@app.get('/health')
def health():
    return {'status': 'ok'}


@app.get('/todos', response_model=list[TodoOut])
def list_todos(session: Session = Depends(get_session)):
    return session.scalars(select(Todo).order_by(Todo.id)).all()


@app.post('/todos', response_model=TodoOut, status_code=201)
def create_todo(data: TodoIn, session: Session = Depends(get_session)):
    todo = Todo(title=data.title, done=False)
    session.add(todo)
    session.commit()
    session.refresh(todo)
    return todo
