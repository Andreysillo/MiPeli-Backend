from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.deps import get_feedback
from app.ratelimit import RateLimit
from app.schemas import Feedback

router = APIRouter(tags=["feedback"])

feedback_limit = RateLimit(limit=10, window=60)


@router.post("/feedback", status_code=204, dependencies=[Depends(feedback_limit)])
async def save_feedback(body: Feedback, coll: Annotated[object, Depends(get_feedback)]):
    """"¿Te sirvieron las recomendaciones?". Pública y anónima: no se guarda ni la cuenta ni la IP. Repetir el id
    (la persona cambió de opinión) reemplaza la valoración anterior."""
    key = str(body.id)
    doc = {**body.model_dump(exclude={"id"}), "_id": key, "at": datetime.now(UTC)}
    await coll.replace_one({"_id": key}, doc, upsert=True)
    return Response(status_code=204)
