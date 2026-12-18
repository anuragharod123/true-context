
import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.rag_pipeline import ask_question, NoReadyDocumentsError


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/query",
    tags=["Query"]
)


class QueryRequest(BaseModel):
    question: str


@router.post("")
@router.post("/")
def query_documents(request: QueryRequest):

    try:
        # Search across all ready documents and generate an answer
        result = ask_question(
            question=request.question
        )

        return result

    except NoReadyDocumentsError as error:
        raise HTTPException(
            status_code=409,
            detail=str(error)
        ) from error

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        ) from error

    except Exception as error:
        # Log the actual error for debugging
        logger.exception("Question answering failed")

        raise HTTPException(
            status_code=500,
            detail="Question answering failed. Check server logs for details."
        ) from error
