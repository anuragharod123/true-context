import logging

from app.database import get_document_by_id, get_ready_document_ids, update_document_status, store_document_chunks
from app.services.s3_service import download_from_s3
from app.services.rag_service import extract_pdf_text, split_documents, generate_embeddings, get_document_retriever, generate_answer


logger = logging.getLogger(__name__)


class DocumentNotFoundError(Exception):
    """Raised when the requested document does not exist."""


class DocumentNotReadyError(Exception):
    """Raised when the document has not completed processing."""


class NoReadyDocumentsError(Exception):
    """Raised when no processed documents are available."""


def process_document(document_id: int) -> dict:

    # Fetch document metadata, including its S3 key, from PostgreSQL
    document = get_document_by_id(document_id)

    if document is None:
        raise DocumentNotFoundError(f"Document with ID {document_id} not found.")

    try:
        # Mark document as currently being processed
        update_document_status(document_id, "processing")

        # Download the original PDF from S3 into memory
        pdf_file = download_from_s3(document["s3_key"])

        try:
            # Extract text page by page from the downloaded PDF
            pages = extract_pdf_text(pdf_file)

        finally:
            # Release the in-memory PDF after text extraction
            pdf_file.close()

        # Split extracted page text into smaller chunks
        chunks = split_documents(pages)

        # Generate one embedding vector for each chunk
        embeddings = generate_embeddings(chunks)

        # Prepare chunk records with their corresponding embeddings
        chunk_records = []

        for chunk_index, (chunk, embedding) in enumerate(zip(chunks, embeddings)):

            chunk_records.append({
                "chunk_index": chunk_index,
                "page_number": chunk.metadata["page_number"],
                "content": chunk.page_content,
                "embedding": embedding,
                "metadata": chunk.metadata
            })

        # Store all chunk records and embeddings in PostgreSQL
        stored_chunks = store_document_chunks(document_id, chunk_records)

        # Mark document as ready after successful storage
        update_document_status(document_id, "ready")

        return {
            "document_id": document_id,
            "filename": document["filename"],
            "pages_extracted": len(pages),
            "chunks_generated": len(chunks),
            "chunks_stored": stored_chunks,
            "status": "ready"
        }

    except Exception as error:

        try:
            # Save the processing error and mark the document as failed
            update_document_status(document_id, "failed", str(error))

        except Exception:
            # Log if we cannot update the failure status in PostgreSQL
            logger.exception("Failed to update document status for ID %s", document_id)

        raise


def ask_question(question: str, k: int = 3) -> dict:

    if not question.strip():
        raise ValueError("Question cannot be empty.")

    # Fetch IDs of all successfully processed documents
    ready_document_ids = get_ready_document_ids()

    if not ready_document_ids:
        raise NoReadyDocumentsError("No processed documents are available.")

    # Retrieve relevant chunks across all ready documents
    retriever = get_document_retriever(document_ids=ready_document_ids, k=k)
    retrieved_documents = retriever.invoke(question)

    # Generate an answer using the retrieved context and capture LLM token usage
    answer, token_usage = generate_answer(question, retrieved_documents)

    # Collect unique document IDs from retrieved chunks
    source_document_ids = set()

    for retrieved_document in retrieved_documents:
        source_document_ids.add(retrieved_document.metadata.get("document_id"))

    # Fetch filenames for the retrieved source documents
    source_documents = {}

    for source_document_id in source_document_ids:

        if source_document_id is not None:
            document = get_document_by_id(source_document_id)

            if document is not None:
                source_documents[source_document_id] = document["filename"]

    # Collect source information and retrieved text for evaluation
    sources = []
    retrieved_context = []

    for retrieved_document in retrieved_documents:

        source_document_id = retrieved_document.metadata.get("document_id")
        filename = source_documents.get(source_document_id, "Unknown")
        page_number = retrieved_document.metadata.get("page_number")
        chunk_index = retrieved_document.metadata.get("chunk_index")

        sources.append({
            "filename": filename,
            "page_number": page_number,
            "chunk_index": chunk_index
        })

        retrieved_context.append({
            "content": retrieved_document.page_content,
            "filename": filename,
            "document_id": source_document_id,
            "page_number": page_number,
            "chunk_index": chunk_index
        })

    return {
        "question": question,
        "answer": answer,
        "retrieved_chunks": len(retrieved_documents),
        "retrieved_context": retrieved_context,
        "sources": sources,
        "token_usage": token_usage
    }


if __name__ == "__main__":

    # Test the complete document ingestion pipeline
    document_id = 34

    result = process_document(document_id)

    print("\nDocument processing completed successfully!")
    print(f"Document ID: {result['document_id']}")
    print(f"Filename: {result['filename']}")
    print(f"Pages extracted: {result['pages_extracted']}")
    print(f"Chunks generated: {result['chunks_generated']}")
    print(f"Chunks stored: {result['chunks_stored']}")
    print(f"Status: {result['status']}")
