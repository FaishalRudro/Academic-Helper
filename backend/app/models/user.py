from sqlalchemy import Column, Integer, String, Boolean, Enum
import enum
from app.core.postgres import Base

class UserRole(str, enum.Enum):
    super_admin = "super_admin"
    teacher = "teacher"  # Expert Teacher role
    user = "user"

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=True)  # nullable for teacher until they accept invite and set password
    role = Column(Enum(UserRole), default=UserRole.user, nullable=False)
    is_active = Column(Boolean, default=True)
    is_verified = Column(Boolean, default=False)
    otp = Column(String, nullable=True)  # for user verification
    # The student's selected class (e.g. "Class6", "Class9-10"). Scopes a
    # student's Q&A to only that class's books. Null for teachers/super-admins
    # (unrestricted) and for students who haven't picked a class yet.
    class_name = Column(String, nullable=True)
