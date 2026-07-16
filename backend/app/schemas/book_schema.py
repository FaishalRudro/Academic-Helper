from pydantic import BaseModel
from typing import Optional, Literal
from datetime import datetime

class BookIngestResponse(BaseModel):
    book_id: str
    book_name: str
    class_name: str
    year: str
    total_chunks: int
    status: Literal["ingested", "already_exists", "failed"]
    message: str
    ingested_at: datetime

class BookInfo(BaseModel):
    book_id: str
    book_name: str
    class_name: str
    year: str
    total_chunks: int
    ingested_at: str

class BookListResponse(BaseModel):
    total: int
    page: int
    size: int
    books: list[BookInfo]

class DeleteResponse(BaseModel):
    book_id: str
    status: str
    message: str
