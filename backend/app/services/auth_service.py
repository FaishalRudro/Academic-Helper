import asyncio
import json
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from fastapi import HTTPException
from datetime import timedelta
from app.models.user import User, UserRole
from app.schemas.user import UserCreate, TeacherCreate, SetPassword, VerifyOTP, ResendOTP, UserLogin
from app.core.security import get_password_hash, verify_password, create_access_token
from app.services.email_service import send_otp_email, send_invitation_email, generate_otp
from app.core.config import settings
from app.core.redis_client import safe_get, safe_setex, safe_delete

# Pending-registration state lives in Redis (key: pending_user:{email}), not
# an in-memory dict, so it survives restarts and is shared across workers,
# and the OTP TTL expires it automatically instead of needing a manual check.
_PENDING_KEY = "pending_user:{email}"


async def _get_pending(email: str) -> dict | None:
    raw = await safe_get(_PENDING_KEY.format(email=email))
    return json.loads(raw) if raw else None


async def _set_pending(email: str, data: dict) -> None:
    await safe_setex(_PENDING_KEY.format(email=email), settings.OTP_EXPIRE_SECONDS, json.dumps(data))


async def _delete_pending(email: str) -> None:
    await safe_delete(_PENDING_KEY.format(email=email))


class AuthService:
    @staticmethod
    async def signup(user_in: UserCreate, db: AsyncSession):
        result = await db.execute(select(User).filter(User.email == user_in.email))
        user = result.scalars().first()
        if user:
            raise HTTPException(status_code=400, detail="Email already registered")

        otp = generate_otp()
        hashed_password = await asyncio.to_thread(get_password_hash, user_in.password)

        await _set_pending(user_in.email, {
            "name": user_in.name,
            "password": hashed_password,
            "otp": otp,
            "attempts": 0,
        })

        await send_otp_email(user_in.email, otp)
        return {"msg": f"OTP sent to {user_in.email}. Please verify your account."}

    @staticmethod
    async def verify_otp(data: VerifyOTP, db: AsyncSession):
        result = await db.execute(select(User).filter(User.email == data.email))
        user = result.scalars().first()
        if user:
            raise HTTPException(status_code=400, detail="User is already registered and verified.")

        pending_user = await _get_pending(data.email)
        if not pending_user:
            raise HTTPException(status_code=404, detail="No pending registration found for this email (it may have expired). Please sign up again.")

        if pending_user["otp"] != data.otp:
            pending_user["attempts"] += 1
            if pending_user["attempts"] >= settings.OTP_MAX_ATTEMPTS:
                await _delete_pending(data.email)
                raise HTTPException(status_code=400, detail="Too many incorrect attempts. Please sign up again.")
            await _set_pending(data.email, pending_user)
            raise HTTPException(status_code=400, detail="Invalid OTP")

        # Insert into the database ONLY after successful verification
        new_user = User(
            name=pending_user["name"],
            email=data.email,
            hashed_password=pending_user["password"],
            role=UserRole.user,
            is_verified=True,
            otp=None
        )
        db.add(new_user)
        await db.commit()
        await db.refresh(new_user)

        await _delete_pending(data.email)
        return new_user

    @staticmethod
    async def resend_otp(data: ResendOTP, db: AsyncSession):
        result = await db.execute(select(User).filter(User.email == data.email))
        user = result.scalars().first()
        if user:
            raise HTTPException(status_code=400, detail="Email is already registered. Please login.")

        pending_user = await _get_pending(data.email)
        if not pending_user:
            raise HTTPException(status_code=404, detail="No pending registration found. Please sign up first.")

        new_otp = generate_otp()
        pending_user["otp"] = new_otp
        pending_user["attempts"] = 0
        await _set_pending(data.email, pending_user)

        await send_otp_email(data.email, new_otp)
        return {"msg": f"A new OTP has been sent to {data.email}."}

    @staticmethod
    async def login(login_data: UserLogin, db: AsyncSession):
        result = await db.execute(select(User).filter(User.email == login_data.email))
        user = result.scalars().first()
        invalid_credentials = HTTPException(status_code=400, detail="Invalid email or password.")
        if not user or not user.hashed_password:
            raise invalid_credentials
        if not await asyncio.to_thread(verify_password, login_data.password, user.hashed_password):
            raise invalid_credentials
        if not user.is_verified:
            raise HTTPException(status_code=400, detail="Account is not verified.")
            
        access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
        access_token = create_access_token(
            data={"sub": user.email, "role": user.role.value}, expires_delta=access_token_expires
        )
        return {
            "access_token": access_token,
            "token_type": "bearer",
            "user": user
        }

    @staticmethod
    async def create_teacher(teacher_in: TeacherCreate, db: AsyncSession):
        result = await db.execute(select(User).filter(User.email == teacher_in.email))
        user = result.scalars().first()
        if user:
            raise HTTPException(status_code=400, detail="Email already exists")
            
        new_teacher = User(
            name=teacher_in.name,
            email=teacher_in.email,
            role=UserRole.teacher,
            is_verified=False
        )
        db.add(new_teacher)
        await db.commit()
        await db.refresh(new_teacher)
        
        await send_invitation_email(new_teacher.email)
        return new_teacher

    @staticmethod
    async def accept_invite(data: SetPassword, db: AsyncSession):
        result = await db.execute(select(User).filter(User.email == data.email, User.role == UserRole.teacher))
        user = result.scalars().first()
        if not user:
            raise HTTPException(status_code=404, detail="Teacher not found")
        if user.is_verified and user.hashed_password:
            raise HTTPException(status_code=400, detail="Account already active")
            
        user.hashed_password = await asyncio.to_thread(get_password_hash, data.password)
        user.is_verified = True
        await db.commit()
        return {"msg": "Password set successfully. You can now login."}
