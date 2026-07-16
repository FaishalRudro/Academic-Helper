from sqlalchemy import Column, Integer, String, Text, JSON, DateTime
from datetime import datetime
from app.core.postgres import Base


class BookContent(Base):
    """Full original book text + chapter list, persisted at upload time.

    ChromaDB only holds (overlapping) chunks — not reconstructable losslessly —
    so the reading view and exam question-generation read the ordered full text
    and chapter table-of-contents from here instead.
    """
    __tablename__ = "book_contents"

    book_id = Column(String, primary_key=True, index=True)  # matches Chroma registry id
    class_name = Column(String, nullable=True, index=True)   # e.g. "Class6"
    subject = Column(String, nullable=True, index=True)      # = book_name (e.g. "গণিত")
    full_markdown = Column(Text, nullable=False)
    chapters = Column(JSON, nullable=False, default=list)    # ordered list of heading titles (TOC)
    created_at = Column(DateTime, default=datetime.utcnow)
