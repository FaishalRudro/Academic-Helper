from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class NoteCreate(BaseModel):
    subject: str = Field(..., min_length=1, max_length=120)
    content: str = Field(..., min_length=1, max_length=20000)
    chapter: Optional[str] = Field(default=None, max_length=200)
    source_type: str = Field(default="manual")  # chat | reading | manual
    book_id: Optional[str] = None


class NoteUpdate(BaseModel):
    content: Optional[str] = Field(default=None, min_length=1, max_length=20000)
    subject: Optional[str] = Field(default=None, min_length=1, max_length=120)
    chapter: Optional[str] = Field(default=None, max_length=200)


class NoteResponse(BaseModel):
    id: int
    subject: str
    chapter: Optional[str] = None
    source_type: str
    book_id: Optional[str] = None
    content: str
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True
