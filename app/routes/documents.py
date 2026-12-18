import os
import uuid
import logging

from fastapi import APIRouter, UploadFile, File, HTTPException
from app.database import get_connection, list_documents, delete_document_by_id
from app.services.s3_service import upload_to_s3, delete_from_s3
from app.rag_pipeline import process_document, DocumentNotFoundError, DocumentNotReadyError


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/documents",
    tags=["Documents"]
)


@router.post("/upload")
def upload_document(file: UploadFile = File(...)):

    # Get the original filename
    original_filename = file.filename or ""

    filename = os.path.basename(
        original_filename.replace("\\", "/")
    )

    # Validate file extension
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="Only PDF files are allowed."
        )

    # Get the actual uploaded file
    uploaded_file = file.file

    # Verify that the uploaded file is actually a PDF
    if uploaded_file.read(5) != b"%PDF-":  # In PDF raw bytes, the first 5 bytes are always "%PDF-"
        raise HTTPException(
            status_code=400,
            detail="Invalid PDF file."
        )

    # Move cursor to the beginning
    uploaded_file.seek(0)

    # Calculate file size
    uploaded_file.seek(0, os.SEEK_END)      # Move cursor to the end of the file
    file_size_bytes = uploaded_file.tell()  # Get the current position (total file size in bytes)
    uploaded_file.seek(0)                   # Moves cursor again to starting

    # Generate a unique S3 key
    s3_key = f"documents/{uuid.uuid4()}.pdf"

    # Upload PDF to S3
    try:
        upload_to_s3(uploaded_file, s3_key)

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail="Failed to upload PDF to S3."
        )

    # Save document metadata in PostgreSQL
    try:
        with get_connection() as connection:

            result = connection.execute(
                """
                INSERT INTO documents
                (filename, s3_key, mime_type, file_size_bytes, status)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id, status;
                """,
                (
                    filename,
                    s3_key,
                    "application/pdf",
                    file_size_bytes,
                    "uploaded"
                )
            ).fetchone()

    except Exception as database_error:

        try:
            # If saving metadata fails, delete the already-uploaded PDF from S3
            delete_from_s3(s3_key)

        except Exception as cleanup_error:
            # Log the cleanup failure so we can investigate the orphaned S3 object
            logger.exception(
                "Failed to delete PDF from S3: %s",
                s3_key
            )

            raise HTTPException(
                status_code=500,
                detail="Database insertion failed and S3 cleanup also failed."
            ) from database_error

        raise HTTPException(
            status_code=500,
            detail="Failed to save document metadata. Uploaded PDF was removed from S3."
        ) from database_error

    # Return upload response
    return {
        "message": "Document uploaded successfully.",
        "document_id": result[0],
        "filename": filename,
        "s3_key": s3_key,
        "status": result[1]
    }


@router.get("/")
def get_all_documents():

    try:
        # Fetch all uploaded documents from PostgreSQL
        documents = list_documents()

        return {
            "documents": documents,
            "total": len(documents)
        }

    except Exception as error:
        logger.exception("Failed to fetch documents")

        raise HTTPException(
            status_code=500,
            detail="Failed to fetch documents."
        ) from error


@router.delete("/{document_id}")
def delete_uploaded_document(document_id: int):

    # Delete document metadata and its associated chunks from PostgreSQL
    document = delete_document_by_id(document_id)

    if document is None:
        raise HTTPException(
            status_code=404,
            detail=f"Document with ID {document_id} not found."
        )

    try:
        # Delete the original PDF from S3 using its storage key
        delete_from_s3(document["s3_key"])

    except Exception as error:
        # The PostgreSQL records are already deleted, but the S3 object may remain
        logger.exception(
            "Failed to delete PDF from S3: %s",
            document["s3_key"]
        )

        raise HTTPException(
            status_code=500,
            detail="Document and chunks were deleted from PostgreSQL, but S3 deletion failed."
        ) from error

    return {
        "message": "Document and associated chunks deleted successfully.",
        "document_id": document["id"],
        "filename": document["filename"]
    }


@router.post("/{document_id}/process")
def process_uploaded_document(document_id: int):

    try:
        # Trigger the complete RAG ingestion pipeline
        result = process_document(document_id)

        return result

    except DocumentNotFoundError as error:
        # Return 404 when the requested document ID does not exist
        raise HTTPException(
            status_code=404,
            detail=str(error)
        ) from error

    except Exception as error:
        # Log the actual processing error for debugging
        logger.exception(
            "Document processing failed for ID %s",
            document_id
        )

        raise HTTPException(
            status_code=500,
            detail="Document processing failed. Check server logs for details."
        ) from error