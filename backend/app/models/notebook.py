from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from datetime import datetime
from app.core.postgres import Base


class Note(Base):
    """A student's saved note, organised by subject (optionally chapter).

    Created from a chat answer, a reading selection, or typed manually
    ("📝 নোটে যোগ করো"). Scoped per user.
    """
    __tablename__ = "notes"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    subject = Column(String, nullable=False, index=True)   # e.g. "গণিত"
    chapter = Column(String, nullable=True)
    source_type = Column(String, nullable=False, default="manual")  # chat | reading | manual
    book_id = Column(String, nullable=True)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
