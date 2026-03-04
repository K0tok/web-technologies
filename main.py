from fastapi import FastAPI
import math
import random

app = FastAPI()


@app.get("/about")
def get_about():
    return {
        "name": "Бодров Константин Олегович",
        "group": "333901",
        "course": 3,
        "university": "НТИ УРФУ",
        "github": "https://github.com/K0tok"
    }


@app.get("/rnd")
def get_random(min: int = 1, max: int = 100):
    if min > max:
        min, max = max, min
    return {"value": random.randint(min, max), "min": min, "max": max}


@app.post("/t_square")
def triangle_square(a: float, b: float, c: float):
    if a <= 0 or b <= 0 or c <= 0:
        return {"error": "Стороны должны быть больше 0"}
    
    if a + b <= c or a + c <= b or b + c <= a:
        return {"error": "Треугольник не существует"}
    
    perimeter = a + b + c
    p = perimeter / 2
    area = math.sqrt(p * (p - a) * (p - b) * (p - c))
    
    return {"a": a, "b": b, "c": c, "perimeter": perimeter, "area": area}


@app.get("/convert/{from_unit}/{to_unit}/{value}")
def convert_units(from_unit: str, to_unit: str, value: float):
    from_unit = from_unit.lower()
    to_unit = to_unit.lower()
    
    if from_unit == to_unit:
        result = value
    elif from_unit == "celsius" and to_unit == "fahrenheit":
        result = value * 9/5 + 32
    elif from_unit == "fahrenheit" and to_unit == "celsius":
        result = (value - 32) * 5/9
    else:
        return {"error": "Неподдерживаемые единицы"}
    
    return {"from_value": value, "from_unit": from_unit, "to_value": result, "to_unit": to_unit}
