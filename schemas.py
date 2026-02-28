from pydantic import BaseModel
from typing import Optional

class UserCreate(BaseModel):
    email: str
    password: str
    username: Optional[str] = None # Поле для имени

class HotelCreate(BaseModel):
    name: str
    city: str
    description: Optional[str] = None
    image_url: Optional[str] = None

class RoomCreate(BaseModel):
    hotel_id: int
    room_number: str
    capacity: float
    price_per_night: float

class BookingCreate(BaseModel):
    hotel_id: int
    check_in: str
    check_out: str