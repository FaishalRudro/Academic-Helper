from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func, or_
from sqlalchemy.orm import joinedload
from fastapi import HTTPException
from app.models.user import User, UserRole
from app.models.chat import Feedback
from app.schemas.admin import UserStatusUpdate, UserRoleUpdate, UserProfileUpdate

class AdminService:
    @staticmethod
    async def get_all_feedbacks(pg_db: AsyncSession, page: int = 1, size: int = 10):
        offset = (page - 1) * size
        
        total_result = await pg_db.execute(select(func.count(Feedback.id)))
        total = total_result.scalar()
        
        feedbacks_result = await pg_db.execute(
            select(Feedback).options(
                joinedload(Feedback.teacher)
            ).order_by(Feedback.created_at.desc()).offset(offset).limit(size)
        )
        feedbacks = feedbacks_result.scalars().all()
        
        # Inject teacher_name
        for fb in feedbacks:
            fb.teacher_name = fb.teacher.name if fb.teacher else "Unknown Teacher"
            
        return {"total": total, "page": page, "size": size, "feedbacks": feedbacks}

    @staticmethod
    async def delete_feedback(pg_db: AsyncSession, feedback_id: int):
        result = await pg_db.execute(select(Feedback).filter(Feedback.id == feedback_id))
        feedback = result.scalars().first()
        if not feedback:
            raise HTTPException(status_code=404, detail="Feedback not found")
        await pg_db.delete(feedback)
        await pg_db.commit()
        return True

    @staticmethod
    async def get_all_users(
        pg_db: AsyncSession, page: int = 1, size: int = 10,
        q: str | None = None, role: UserRole | None = None, class_name: str | None = None,
    ):
        offset = (page - 1) * size

        filters = []
        if q:
            like = f"%{q.strip()}%"
            filters.append(or_(User.name.ilike(like), User.email.ilike(like)))
        if role:
            filters.append(User.role == role)
        if class_name:
            filters.append(User.class_name == class_name)

        base = select(User)
        count_stmt = select(func.count(User.id))
        for f in filters:
            base = base.where(f)
            count_stmt = count_stmt.where(f)

        total = (await pg_db.execute(count_stmt)).scalar()
        users_result = await pg_db.execute(base.order_by(User.id.asc()).offset(offset).limit(size))
        users = users_result.scalars().all()

        return {"total": total, "page": page, "size": size, "users": users}

    @staticmethod
    async def update_user_profile(pg_db: AsyncSession, user_id: int, profile_update: UserProfileUpdate):
        result = await pg_db.execute(select(User).filter(User.id == user_id))
        user = result.scalars().first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        if user.role == UserRole.super_admin:
            raise HTTPException(status_code=400, detail="Cannot edit a super admin's profile here")

        if profile_update.name is not None:
            name = profile_update.name.strip()
            if len(name) < 2:
                raise HTTPException(status_code=422, detail="Name must be at least 2 characters.")
            user.name = name
        if profile_update.class_name is not None:
            user.class_name = profile_update.class_name.strip() or None

        await pg_db.commit()
        await pg_db.refresh(user)
        return user

    @staticmethod
    async def update_user_status(pg_db: AsyncSession, user_id: int, status_update: UserStatusUpdate):
        result = await pg_db.execute(select(User).filter(User.id == user_id))
        user = result.scalars().first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        if user.role == UserRole.super_admin:
            raise HTTPException(status_code=400, detail="Cannot deactivate a super admin")
        
        user.is_active = status_update.is_active
        await pg_db.commit()
        return user

    @staticmethod
    async def update_user_role(pg_db: AsyncSession, user_id: int, role_update: UserRoleUpdate):
        result = await pg_db.execute(select(User).filter(User.id == user_id))
        user = result.scalars().first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        if user.role == UserRole.super_admin:
            raise HTTPException(status_code=400, detail="Cannot change role of a super admin")
        if role_update.role == UserRole.super_admin:
            raise HTTPException(status_code=400, detail="Promoting to super admin isn't supported from this screen")

        user.role = role_update.role
        if role_update.role != UserRole.user:
            user.class_name = None
        await pg_db.commit()
        return user

    @staticmethod
    async def delete_user(pg_db: AsyncSession, user_id: int):
        result = await pg_db.execute(select(User).filter(User.id == user_id))
        user = result.scalars().first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        if user.role == UserRole.super_admin:
            raise HTTPException(status_code=400, detail="Cannot delete a super admin")
            
        await pg_db.delete(user)
        await pg_db.commit()
        return True
