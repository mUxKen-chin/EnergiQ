from sqlalchemy.orm import Session
from .database import SessionLocal
from .models import User
from .config import settings
from .security import hash_password

def seed():
    if not settings.admin_password:
        print('ADMIN_PASSWORD is empty; skipping administrator seed. Set it in .env.')
        return
    db: Session=SessionLocal()
    try:
        email=settings.admin_email.lower()
        user=db.query(User).filter(User.email==email).first()
        if user:
            if user.role!='ADMIN': raise RuntimeError('Configured ADMIN_EMAIL belongs to a non-admin account; refusing to change its role.')
            print(f'Administrator already exists: {email}')
            return
        db.add(User(full_name='System Administrator',email=email,password_hash=hash_password(settings.admin_password),role='ADMIN',status='ACTIVE'))
        db.commit(); print(f'Administrator created: {email}')
    finally: db.close()
if __name__=='__main__': seed()
