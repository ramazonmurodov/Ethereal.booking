from sqlalchemy.orm import Session
from models import Booking, Room
from datetime import date

def create_booking(db: Session, user_id: int, room_id: int, check_in: date, check_out: date):
    days = (check_out - check_in).days
    if days <= 0:
        return None

    existing = db.query(Booking).filter(
        Booking.room_id == room_id,
        Booking.check_in < check_out,
        Booking.check_out > check_in
    ).first()

    if existing:
        return None

    room = db.query(Room).filter(Room.id == room_id).first()
    if not room:
        return None

    total_price = days * room.price_per_night

    db_booking = Booking(
        user_id=user_id,
        room_id=room_id,
        check_in=check_in,
        check_out=check_out,
        total_price=total_price,
    )

    db.add(db_booking)
    db.commit()
    db.refresh(db_booking)
    return db_booking