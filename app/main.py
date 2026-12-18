from fastapi import FastAPI

from app.routes.documents import router as documents_router
from app.routes.query import router as query_router


app = FastAPI(
    title="TrueContext API",
    description="Document Intelligence and RAG Application",
    version="1.0.0"
)


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "TrueContext"}


# Register document upload and processing routes
app.include_router(documents_router)
# Register question-answering routes
app.include_router(query_router)
