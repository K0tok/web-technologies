import random
import re
from typing import Optional, List

from fastapi import FastAPI
from pydantic import BaseModel, Field, field_validator

app = FastAPI()

users_db = { }
items_db = { }

class UserCreate(BaseModel):
    username: str = Field(min_length = 3, max_length = 50)
    email: str
    password: str = Field(min_length = 8)
    full_name: Optional[str] = None
    age: Optional[int] = Field(None, ge = 18, le = 120)
    is_active: bool = True

    @field_validator("username")
    @classmethod
    def check_username(cls, v):
        if not re.match(r"^[a-zA-Z0-9]+$", v):
            raise ValueError("Только буквы и цифры")
        return v

    @field_validator("email")
    @classmethod
    def check_email(cls, v):
        if "@" not in v or "." not in v:
            raise ValueError("Невалидный email")
        return v

    @field_validator("password")
    @classmethod
    def check_password(cls, v):
        if not any(c.isdigit() for c in v) or not any(c.isalpha() for c in v):
            raise ValueError("Пароль должен содержать цифры и буквы")
        return v

@app.post("/users")
def create_user(user: UserCreate):
    user_id = random.randint(10000, 99999)
    new_user = {
        "id":        user_id,
        "username":  user.username,
        "email":     user.email,
        "full_name": user.full_name,
        "age":       user.age,
        "is_active": user.is_active
    }
    users_db[user_id] = new_user
    return new_user


class ItemCreate(BaseModel):
    name: str = Field(min_length = 3, max_length = 100)
    description: Optional[str] = Field(None, max_length = 1000)
    price: float = Field(ge = 0.01, le = 1_000_000)
    tax: float = Field(0, ge = 0, le = 100)
    tags: List[str] = Field(default_factory = list)
    quantity: int = Field(0, ge = 0, le = 1000)

@app.post("/items")
def create_item(item: ItemCreate):
    item_id = random.randint(10000, 99999)
    price_with_tax = item.price * (1 + item.tax / 100)
    return {
        "id":             item_id,
        "name":           item.name,
        "description":    item.description,
        "price":          item.price,
        "tax":            item.tax,
        "price_with_tax": price_with_tax,
        "tags":           item.tags,
        "quantity":       item.quantity
    }


class FilterUserInput(BaseModel):
    name: str
    age: int
    active: bool

class FilterCriteria(BaseModel):
    min_age: Optional[int] = Field(None, ge = 0, le = 150)
    max_age: Optional[int] = Field(None, ge = 0, le = 150)
    active_only: Optional[bool] = None

class FilterRequest(BaseModel):
    users: List[FilterUserInput]
    filters: FilterCriteria

@app.post("/filter-users")
def filter_users(request: FilterRequest):
    filtered = []
    for user in request.users:
        if request.filters.min_age and user.age < request.filters.min_age:
            continue
        if request.filters.max_age and user.age > request.filters.max_age:
            continue
        if request.filters.active_only and not user.active:
            continue
        filtered.append(user)

    return {
        "total_input":     len(request.users),
        "filtered_count":  len(filtered),
        "filtered_users":  filtered,
        "applied_filters": request.filters
    }


class UserUpdate(BaseModel):
    email: Optional[str] = None
    full_name: Optional[str] = None
    age: Optional[int] = Field(None, ge = 18, le = 120)
    is_active: Optional[bool] = None

    @field_validator("email")
    @classmethod
    def check_email(cls, v):
        if v and ("@" not in v or "." not in v):
            raise ValueError("Невалидный email")
        return v

@app.put("/users/{user_id}")
def update_user(user_id: int, user_update: UserUpdate):
    if user_id not in users_db:
        users_db[user_id] = {
            "id":        user_id,
            "username":  "user" + str(random.randint(100, 999)),
            "email":     "random@example.com",
            "full_name": "Random User",
            "age":       random.randint(18, 60),
            "is_active": True
        }

    user = users_db[user_id]
    update_data = user_update.model_dump(exclude_unset = True)
    user.update(update_data)
    return user


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host = "0.0.0.0", port = 8000)
