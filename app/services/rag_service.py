from io import BytesIO

from sqlalchemy.engine import URL

from pypdf import PdfReader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_openai import OpenAIEmbeddings, ChatOpenAI
from langchain_postgres import PGEngine, PGVectorStore

from app.config import OPENAI_API_KEY, DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD


def get_embedding_model():

    if not OPENAI_API_KEY:
        raise ValueError("OPENAI_API_KEY is missing from environment variables.")

    return OpenAIEmbeddings(
        model="text-embedding-3-small",
        dimensions=1536,
        api_key=OPENAI_API_KEY
    )


def extract_pdf_text(pdf_file: BytesIO) -> list[Document]:

    # PdfReader accepts a file-like object, so we can process the PDF directly from memory
    pdf_reader = PdfReader(pdf_file)

    pages = []

    for page_number, page in enumerate(pdf_reader.pages, start=1):

        page_text = page.extract_text() or ""

        if page_text.strip():
            pages.append(
                Document(
                    page_content=page_text,
                    metadata={
                        "page_number": page_number
                    }
                )
            )

    if not pages:
        raise ValueError("No extractable text found in the PDF.")

    return pages


def split_documents(pages: list[Document], chunk_size: int = 500, chunk_overlap: int = 50) -> list[Document]:

    if not pages:
        raise ValueError("No PDF pages provided for chunking.")

    if chunk_size <= chunk_overlap:
        raise ValueError("Chunk size must be greater than chunk overlap.")

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        add_start_index=True
    )

    # split_documents preserves page_number metadata in every generated chunk
    chunks = splitter.split_documents(pages)

    return chunks


def generate_embeddings(chunks: list[Document]) -> list[list[float]]:

    if not chunks:
        raise ValueError("No chunks provided for embedding generation.")

    # Extract text content from LangChain Documents
    texts = [chunk.page_content for chunk in chunks]

    # Generate one embedding vector for each text chunk
    embeddings = get_embedding_model().embed_documents(texts)

    # Ensure every chunk has a corresponding embedding
    if len(embeddings) != len(chunks):
        raise ValueError("Number of embeddings does not match number of chunks.")

    return embeddings


def get_document_retriever(document_ids: list[int], k: int = 4):

    if not document_ids:
        raise ValueError("No processed documents available for retrieval.")

    # Create the database connection URL for LangChain
    connection_url = URL.create(
        drivername="postgresql+asyncpg",
        username=DB_USER,
        password=DB_PASSWORD,
        host=DB_HOST,
        port=DB_PORT,
        database=DB_NAME
    )

    # Create LangChain's PostgreSQL engine
    pg_engine = PGEngine.from_connection_string(
        url=connection_url,
        connect_args={"ssl": "require"}
    )

    # Connect LangChain to our existing document_chunks table
    vector_store = PGVectorStore.create_sync(
        engine=pg_engine,
        embedding_service=get_embedding_model(),
        table_name="document_chunks",
        schema_name="public",
        id_column="id",
        content_column="content",
        embedding_column="embedding",
        metadata_json_column="metadata",
        metadata_columns=["document_id", "chunk_index", "page_number"]
    )

    # Create a Retriever that searches across all ready documents
    retriever = vector_store.as_retriever(
        search_kwargs={
            "k": k,
            "filter": {
                "document_id": {
                    "$in": document_ids
                }
            }
        }
    )

    return retriever


def generate_answer(question: str, retrieved_documents: list[Document]) -> tuple[str, dict | None]:

    if not question.strip():
        raise ValueError("Question cannot be empty.")

    if not retrieved_documents:
        return "I couldn't find relevant information in the uploaded documents.", None

    # Combine retrieved chunks into a single context for the LLM
    context = "\n\n".join(
        f"Page {document.metadata.get('page_number', 'Unknown')}:\n{document.page_content}"
        for document in retrieved_documents
    )

    # Initialize the OpenAI chat model
    chat_model = ChatOpenAI(
        model="gpt-6-luna",
        api_key=OPENAI_API_KEY,
        use_responses_api=True
    )

    # System prompt defines how the LLM should answer
    system_prompt = """
    You RAG System.
    Answer the user's question using only the provided document context.
    If user ask question not related to context, answer "I couldn't find relevant information in the uploaded documents."
    Do not invent facts or use external knowledge.
    (Ans in 100 words max, plain text, no markdown, no code blocks, no lists, no bullet points)
    """

    # Send the question and retrieved context to the LLM
    response = chat_model.invoke([
        ("system", system_prompt),
        ("human", f"Document Context:\n{context}\n\nQuestion:\n{question}")
    ])

    # Extract token usage reported by the LLM provider through LangChain metadata
    usage_metadata = response.usage_metadata
    token_usage = None

    if usage_metadata:
        token_usage = {
            "input_tokens": usage_metadata.get("input_tokens"),
            "output_tokens": usage_metadata.get("output_tokens"),
            "total_tokens": usage_metadata.get("total_tokens")
        }

    for content_block in response.content:
        if isinstance(content_block, dict) and content_block.get("type") == "text":
            return content_block["text"], token_usage

    raise ValueError("LLM response does not contain a text answer.")


if __name__ == "__main__":

    from app.database import get_ready_document_ids

    # Fetch IDs of all successfully processed documents
    ready_document_ids = get_ready_document_ids()

    print(f"Ready document IDs: {ready_document_ids}")

    # Test retrieval and answer generation across all ready documents
    question = "What technologies have I worked with?"

    retriever = get_document_retriever(document_ids=ready_document_ids, k=1)

    retrieved_documents = retriever.invoke(question)

    print(f"\nQuestion: {question}")
    print(f"Retrieved chunks: {len(retrieved_documents)}")

    # Generate an answer using the retrieved context
    answer, token_usage = generate_answer(question, retrieved_documents)

    print("\nGenerated Answer:")
    print(answer)
    print("\nToken Usage:")
    print(token_usage)
