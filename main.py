import os
from datetime import datetime
from typing import List

from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from jose import jwt, JWTError
from dotenv import load_dotenv

import models, schemas, crud, auth
from database import SessionLocal, engine, Base

# --- КОНФИГУРАЦИЯ ---
load_dotenv()

SECRET_KEY = os.getenv("SECRET_KEY")
ALGORITHM = os.getenv("ALGORITHM")

app = FastAPI(title="Ethereal Hotels API")

# Автоматическое создание таблиц
Base.metadata.create_all(bind=engine)

# Подключение статики
app.mount("/static", StaticFiles(directory="static"), name="static")

# OAuth2 для JWT
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")


# --- DEPENDENCIES (Зависимости) ---

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user_id(token: str = Depends(oauth2_scheme)):
    """Проверяет токен и возвращает ID пользователя"""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Сессия истекла или вы не авторизованы",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: int = payload.get("user_id")
        if user_id is None:
            raise credentials_exception
        return user_id
    except JWTError:
        raise credentials_exception


# --- HTML ROUTES (Маршруты для страниц) ---

@app.get("/")
@app.get("/index.html")
async def read_index():
    return FileResponse("index.html")


@app.get("/hotel.html")
async def read_hotel():
    return FileResponse("hotel.html")


@app.get("/profile.html")
async def read_profile():
    return FileResponse("profile.html")


@app.get("/login.html")
async def read_login():
    return FileResponse("login.html")


# --- AUTH ROUTES (Регистрация и Вход) ---

@app.post("/register")
def register(user_data: schemas.UserCreate, db: Session = Depends(get_db)):
    db_user = db.query(models.User).filter(models.User.email == user_data.email).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Этот email уже занят")

    # ДОБАВЛЕНО: сохранение username
    new_user = models.User(
        email=user_data.email,
        username=user_data.username,
        password_hash=auth.hash_password(user_data.password)
    )
    db.add(new_user)
    db.commit()
    return {"message": "Регистрация успешна"}


@app.post("/login")
def login(user_data: schemas.UserCreate, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == user_data.email).first()
    if not user or not auth.verify_password(user_data.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Неверная почта или пароль")

    # В данные токена можно добавить имя
    access_token = auth.create_access_token(data={"sub": user.email, "user_id": user.id})

    # Возвращаем токен И имя пользователя для фронтенда
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "username": user.username  # Чтобы фронт сразу знал имя
    }


# --- HOTEL ROUTES (Отели) ---

@app.get("/hotels/")
def list_hotels(db: Session = Depends(get_db)):
    hotels = db.query(models.Hotel).all()
    result = []
    for hotel in hotels:
        room = db.query(models.Room).filter(models.Room.hotel_id == hotel.id).first()
        price = room.price_per_night if room else 0
        result.append({
            "id": hotel.id,
            "name": hotel.name,
            "city": hotel.city,
            "description": hotel.description,
            "image_url": hotel.image_url,
            "price": price
        })
    return result


@app.get("/hotels/{hotel_id}")
def get_hotel(hotel_id: int, db: Session = Depends(get_db)):
    hotel = db.query(models.Hotel).filter(models.Hotel.id == hotel_id).first()
    if not hotel:
        raise HTTPException(status_code=404, detail="Отель не найден")
    room = db.query(models.Room).filter(models.Room.hotel_id == hotel_id).first()
    return {
        "id": hotel.id, "name": hotel.name, "city": hotel.city,
        "description": hotel.description, "image_url": hotel.image_url,
        "price": room.price_per_night if room else 0
    }


# --- BOOKING ROUTES (Бронирования) ---

@app.post("/bookings/")
def book_room(booking: schemas.BookingCreate, db: Session = Depends(get_db),
              user_id: int = Depends(get_current_user_id)):
    room = db.query(models.Room).filter(models.Room.hotel_id == booking.hotel_id).first()
    if not room:
        raise HTTPException(status_code=404, detail="Номера не найдены")

    try:
        d_in = datetime.strptime(booking.check_in, "%Y-%m-%d").date()
        d_out = datetime.strptime(booking.check_out, "%Y-%m-%d").date()
    except:
        raise HTTPException(status_code=400, detail="Ошибка формата даты")

    if d_in >= d_out:
        raise HTTPException(status_code=400, detail="Дата выезда должна быть после заезда")

    res = crud.create_booking(db=db, user_id=user_id, room_id=room.id, check_in=d_in, check_out=d_out)
    if not res:
        raise HTTPException(status_code=400, detail="Даты уже заняты")
    return res


@app.get("/bookings/")
def get_my_bookings(db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    bookings = db.query(models.Booking).filter(models.Booking.user_id == user_id).all()
    today = datetime.now().date()

    result = []
    for b in bookings:
        # Определение статуса
        status_text = "Предстоит" if b.check_in > today else "Завершена"
        if b.check_in <= today <= b.check_out:
            status_text = "Активна"

        result.append({
            "id": b.id,
            "hotel_name": b.room.hotel.name,
            "city": b.room.hotel.city,
            "check_in": b.check_in.strftime("%Y-%m-%d"),
            "check_out": b.check_out.strftime("%Y-%m-%d"),
            "total_price": b.total_price,
            "status": status_text
        })
    return result


@app.put("/bookings/{booking_id}")
def update_booking(booking_id: int, booking_data: schemas.BookingCreate, db: Session = Depends(get_db),
                   user_id: int = Depends(get_current_user_id)):
    booking = db.query(models.Booking).filter(models.Booking.id == booking_id,
                                              models.Booking.user_id == user_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Бронирование не найдено")

    try:
        d_in = datetime.strptime(booking_data.check_in, "%Y-%m-%d").date()
        d_out = datetime.strptime(booking_data.check_out, "%Y-%m-%d").date()
    except:
        raise HTTPException(status_code=400, detail="Ошибка формата даты")

    if d_in >= d_out:
        raise HTTPException(status_code=400, detail="Неверный интервал дат")

    booking.check_in = d_in
    booking.check_out = d_out
    # Пересчет цены
    booking.total_price = (d_out - d_in).days * booking.room.price_per_night

    db.commit()
    return {"message": "Даты обновлены успешно"}


@app.delete("/bookings/{booking_id}")
def cancel_booking(booking_id: int, db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    booking = db.query(models.Booking).filter(models.Booking.id == booking_id,
                                              models.Booking.user_id == user_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Бронирование не найдено")

    db.delete(booking)
    db.commit()
    return {"message": "Бронирование успешно отменено"}


# --- SYSTEM (Настройка базы) ---

@app.get("/setup_db")
def setup_db(db: Session = Depends(get_db)):
    # Очистка старых данных
    db.query(models.Booking).delete()
    db.query(models.Room).delete()
    db.query(models.Hotel).delete()
    db.commit()

    test_data = [
        {"name": "Hilton Garden", "city": "Москва", "desc": "Премиум отдых в центре столицы.",
         "img": "https://images.unsplash.com/photo-1566073771259-6a8506099945?w=800", "price": 250.0},
        {"name": "Ethereal Panoramic", "city": "Санкт-Петербург", "desc": "Потрясающий вид на Неву и мосты.",
         "img": "https://images.unsplash.com/photo-1582719478250-c89cae4dc85b?w=800", "price": 180.0},
        {"name": "Grand Royal", "city": "Сочи", "desc": "Морской бриз и люксовый сервис.",
         "img": "https://images.unsplash.com/photo-1520250497591-112f2f40a3f4?w=800", "price": 320.0}
    ]

    for item in test_data:
        h = models.Hotel(name=item["name"], city=item["city"], description=item["desc"], image_url=item["img"])
        db.add(h)
        db.commit()
        db.refresh(h)
        # Создаем комнату для каждого отеля
        r = models.Room(hotel_id=h.id, room_number=f"{h.id}01", capacity=2, price_per_night=item["price"])
        db.add(r)

    db.commit()
    return {"status": "База данных успешно настроена и заполнена"}