import hashlib
import re
import secrets
import sqlite3
from datetime import datetime
from typing import Literal, Optional

from fastapi import Cookie, Depends, FastAPI, HTTPException, Query, Response, status
from pydantic import BaseModel, Field, field_validator


DB_PATH = "app.db"
PASSWORD_PATTERN = re.compile(r"^(?=.*[A-Za-z])(?=.*\d).{8,}$")
USER_PASSWORD_COLUMN = "password_hash"
HAS_LEGACY_HASHED_PASSWORD = False

app = FastAPI(title="Simple Tasks API")


class UserCreate(BaseModel):
    login: str = Field(min_length=3, max_length=100)
    password: str

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if not PASSWORD_PATTERN.match(value):
            raise ValueError("Пароль должен быть не короче 8 символов и содержать хотя бы одну букву и одну цифру")
        return value


class LoginData(BaseModel):
    login: str
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    priority: int = Field(ge=1, le=5)
    deadline: datetime
    description: str = ""
    status: str = Field(default="new", min_length=1, max_length=50)


class TaskUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    priority: Optional[int] = Field(default=None, ge=1, le=5)
    deadline: Optional[datetime] = None
    description: Optional[str] = None
    status: Optional[str] = Field(default=None, min_length=1, max_length=50)


class TaskOut(TaskCreate):
    id: int
    owner_id: int


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def get_current_user_id(
    auth_token: str | None = Cookie(default=None, include_in_schema=False),
    db: sqlite3.Connection = Depends(get_db),
) -> int:
    if auth_token and auth_token.strip():
        actual_token = auth_token.strip()
    else:
        raise HTTPException(status_code=401, detail="Сначала выполните /auth/login")

    row = db.execute(
        "SELECT id FROM users WHERE auth_token = ?",
        (actual_token,),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=401, detail="Неверный токен")
    return row["id"]


def row_to_task(row: sqlite3.Row) -> TaskOut:
    return TaskOut(
        id=row["id"],
        title=row["title"],
        priority=row["priority"],
        deadline=datetime.fromisoformat(row["deadline"]),
        description=row["description"],
        status=row["status"],
        owner_id=row["owner_id"],
    )


@app.on_event("startup")
def startup():
    global USER_PASSWORD_COLUMN
    global HAS_LEGACY_HASHED_PASSWORD
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                login TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                priority INTEGER NOT NULL,
                deadline TEXT NOT NULL,
                description TEXT NOT NULL,
                status TEXT NOT NULL,
                owner_id INTEGER NOT NULL,
                FOREIGN KEY(owner_id) REFERENCES users(id)
            )
            """
        )
        user_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()
        }
        HAS_LEGACY_HASHED_PASSWORD = "hashed_password" in user_columns
        if "password_hash" not in user_columns and "hashed_password" in user_columns:
            conn.execute("ALTER TABLE users ADD COLUMN password_hash TEXT")
            conn.execute(
                "UPDATE users SET password_hash = hashed_password WHERE password_hash IS NULL"
            )
            USER_PASSWORD_COLUMN = "password_hash"
        elif "password_hash" in user_columns:
            USER_PASSWORD_COLUMN = "password_hash"
        elif "hashed_password" in user_columns:
            USER_PASSWORD_COLUMN = "hashed_password"
        if "auth_token" not in user_columns:
            conn.execute("ALTER TABLE users ADD COLUMN auth_token TEXT")

        conn.commit()


@app.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register_user(payload: UserCreate, db: sqlite3.Connection = Depends(get_db)):
    password_hash = hash_password(payload.password)
    try:
        if USER_PASSWORD_COLUMN == "password_hash" and HAS_LEGACY_HASHED_PASSWORD:
            cursor = db.execute(
                """
                INSERT INTO users(login, password_hash, hashed_password)
                VALUES (?, ?, ?)
                """,
                (payload.login, password_hash, password_hash),
            )
        else:
            cursor = db.execute(
                f"INSERT INTO users(login, {USER_PASSWORD_COLUMN}) VALUES (?, ?)",
                (payload.login, password_hash),
            )
        db.commit()
    except sqlite3.IntegrityError as exc:
        if "UNIQUE constraint failed: users.login" in str(exc):
            raise HTTPException(status_code=400, detail="Логин уже занят") from exc
        raise HTTPException(status_code=400, detail="Ошибка при регистрации пользователя") from exc
    return {"id": cursor.lastrowid, "login": payload.login}


@app.post("/auth/login", response_model=TokenOut)
def login_user(payload: LoginData, response: Response, db: sqlite3.Connection = Depends(get_db)):
    row = db.execute(
        f"SELECT id, {USER_PASSWORD_COLUMN} as password_hash FROM users WHERE login = ?",
        (payload.login,),
    ).fetchone()
    if not row or row["password_hash"] != hash_password(payload.password):
        raise HTTPException(status_code=401, detail="Неверный логин или пароль")

    token = secrets.token_hex(24)
    db.execute("UPDATE users SET auth_token = ? WHERE id = ?", (token, row["id"]))
    db.commit()
    response.set_cookie(key="auth_token", value=token, httponly=True, samesite="lax")
    return TokenOut(access_token=token)


@app.post("/tasks", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def create_task(
    payload: TaskCreate,
    user_id: int = Depends(get_current_user_id),
    db: sqlite3.Connection = Depends(get_db),
):
    cursor = db.execute(
        """
        INSERT INTO tasks(title, priority, deadline, description, status, owner_id)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            payload.title,
            payload.priority,
            payload.deadline.isoformat(),
            payload.description,
            payload.status,
            user_id,
        ),
    )
    db.commit()
    row = db.execute("SELECT * FROM tasks WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return row_to_task(row)


@app.get("/tasks", response_model=list[TaskOut])
def list_tasks(
    status_filter: str | None = Query(default=None, alias="status"),
    sort_by_deadline: Literal["asc", "desc"] = Query(default="asc"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=10, ge=1, le=100),
    user_id: int = Depends(get_current_user_id),
    db: sqlite3.Connection = Depends(get_db),
):
    order = "ASC" if sort_by_deadline == "asc" else "DESC"
    if status_filter:
        rows = db.execute(
            f"""
            SELECT * FROM tasks
            WHERE owner_id = ? AND status = ?
            ORDER BY deadline {order}
            LIMIT ? OFFSET ?
            """,
            (user_id, status_filter, limit, skip),
        ).fetchall()
    else:
        rows = db.execute(
            f"""
            SELECT * FROM tasks
            WHERE owner_id = ?
            ORDER BY deadline {order}
            LIMIT ? OFFSET ?
            """,
            (user_id, limit, skip),
        ).fetchall()
    return [row_to_task(row) for row in rows]


@app.get("/tasks/{task_id}", response_model=TaskOut)
def get_task(
    task_id: int,
    user_id: int = Depends(get_current_user_id),
    db: sqlite3.Connection = Depends(get_db),
):
    row = db.execute(
        "SELECT * FROM tasks WHERE id = ? AND owner_id = ?",
        (task_id, user_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    return row_to_task(row)


@app.put("/tasks/{task_id}", response_model=TaskOut)
def update_task(
    task_id: int,
    payload: TaskUpdate,
    user_id: int = Depends(get_current_user_id),
    db: sqlite3.Connection = Depends(get_db),
):
    row = db.execute(
        "SELECT * FROM tasks WHERE id = ? AND owner_id = ?",
        (task_id, user_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Задача не найдена")

    data = payload.model_dump(exclude_unset=True)
    if not data:
        return row_to_task(row)

    if "deadline" in data and data["deadline"] is not None:
        data["deadline"] = data["deadline"].isoformat()

    set_clause = ", ".join([f"{key} = ?" for key in data.keys()])
    values = list(data.values()) + [task_id, user_id]
    db.execute(f"UPDATE tasks SET {set_clause} WHERE id = ? AND owner_id = ?", values)
    db.commit()

    updated = db.execute(
        "SELECT * FROM tasks WHERE id = ? AND owner_id = ?",
        (task_id, user_id),
    ).fetchone()
    return row_to_task(updated)


@app.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(
    task_id: int,
    user_id: int = Depends(get_current_user_id),
    db: sqlite3.Connection = Depends(get_db),
):
    cursor = db.execute(
        "DELETE FROM tasks WHERE id = ? AND owner_id = ?",
        (task_id, user_id),
    )
    db.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    return None
