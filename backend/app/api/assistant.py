"""
Personal AI assistant — adaptive to each student's exam performance.

Weakness is derived purely from graded exam attempts (StudentWeakness, updated in
app/api/exams.py on submit). No hardcoded topics: subjects/chapters come from the
student's own results. The dashboard + recommendations let the assistant point the
student at exactly the chapters they're weakest in (to re-read or re-practice).
"""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.postgres import get_pg_db
from app.models.user import User
from app.models.exam import StudentWeakness
from app.middleware.auth import require_any_user

router = APIRouter()


@router.get("/assistant/weakness", summary="My per-chapter performance (weak→strong)")
async def my_weakness(pg_db: AsyncSession = Depends(get_pg_db), current_user: User = Depends(require_any_user)):
    rows = (await pg_db.execute(
        select(StudentWeakness)
        .where(StudentWeakness.user_id == current_user.id)
        .order_by(StudentWeakness.avg_score.asc())
    )).scalars().all()
    items = [{
        "subject": w.subject, "chapter": w.chapter,
        "avg_score": round(w.avg_score, 3), "percent": round(w.avg_score * 100),
        "attempts": w.attempts_count, "level": w.level,
        "updated_at": w.updated_at.isoformat() if w.updated_at else None,
    } for w in rows]
    total = len(items)
    weak = [i for i in items if i["level"] == "weak"]
    return {
        "items": items,
        "summary": {
            "tracked": total,
            "weak": len(weak),
            "ok": len([i for i in items if i["level"] == "ok"]),
            "strong": len([i for i in items if i["level"] == "strong"]),
        },
    }


@router.get("/assistant/recommendations", summary="What to practice next (weakest chapters)")
async def recommendations(limit: int = 5, pg_db: AsyncSession = Depends(get_pg_db), current_user: User = Depends(require_any_user)):
    rows = (await pg_db.execute(
        select(StudentWeakness)
        .where(StudentWeakness.user_id == current_user.id, StudentWeakness.level != "strong")
        .order_by(StudentWeakness.avg_score.asc())
        .limit(max(1, min(limit, 20)))
    )).scalars().all()
    if not rows:
        return {"recommendations": [], "message": "এখনো যথেষ্ট পরীক্ষা দাওনি — কিছু চ্যাপ্টারে পরীক্ষা দিলে তোমার দুর্বল জায়গা বুঝে সাহায্য করতে পারব।"}
    recs = [{
        "subject": w.subject, "chapter": w.chapter, "percent": round(w.avg_score * 100), "level": w.level,
        "action": "practice" if w.level == "weak" else "review",
        "message": (f"'{w.chapter or w.subject}' — গড় {round(w.avg_score*100)}%। "
                    + ("এই অধ্যায়ে আরও অনুশীলন দরকার।" if w.level == "weak" else "একটু ঝালিয়ে নাও।")),
    } for w in rows]
    return {"recommendations": recs}
