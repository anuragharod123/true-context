import json
import psycopg

from app.config import DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD


def get_connection():
    return psycopg.connect(
        host=DB_HOST,
        port=DB_PORT,
        dbname=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
        connect_timeout=10,
        sslmode="require"
    )


def get_document_by_id(document_id: int) -> dict | None:

    with get_connection() as connection:

        result = connection.execute(
            """
            SELECT
                id,
                filename,
                s3_key,
                mime_type,
                file_size_bytes,
                status,
                error_message
            FROM documents
            WHERE id = %s;
            """,
            (document_id,)
        ).fetchone()

    # Return None when no document exists with the given ID
    if result is None:
        return None

    # Convert the database row into a dictionary for easier access
    return {
        "id": result[0],
        "filename": result[1],
        "s3_key": result[2],
        "mime_type": result[3],
        "file_size_bytes": result[4],
        "status": result[5],
        "error_message": result[6]
    }


def list_documents() -> list[dict]:

    with get_connection() as connection:

        results = connection.execute(
            """
            SELECT id, filename, file_size_bytes, status, created_at
            FROM documents
            ORDER BY created_at DESC;
            """
        ).fetchall()

    # Convert all database rows into dictionaries
    return [
        {
            "id": row[0],
            "filename": row[1],
            "file_size_bytes": row[2],
            "status": row[3],
            "created_at": row[4]
        }
        for row in results
    ]


def get_ready_document_ids() -> list[int]:

    with get_connection() as connection:

        results = connection.execute(
            """
            SELECT id
            FROM documents
            WHERE status = 'ready'
            ORDER BY id;
            """
        ).fetchall()

    # Extract document IDs from the returned database rows
    return [row[0] for row in results]


def delete_document_by_id(document_id: int) -> dict | None:

    with get_connection() as connection:

        result = connection.execute(
            """
            DELETE FROM documents
            WHERE id = %s
            RETURNING id, filename, s3_key;
            """,
            (document_id,)
        ).fetchone()

    # Return None if the requested document ID does not exist
    if result is None:
        return None

    # Deleting the parent document also deletes its chunks through ON DELETE CASCADE
    return {
        "id": result[0],
        "filename": result[1],
        "s3_key": result[2]
    }


def update_document_status(document_id: int, status: str, error_message: str | None = None) -> dict | None:

    with get_connection() as connection:

        result = connection.execute(
            """
            UPDATE documents
            SET
                status = %s,
                error_message = %s,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = %s
            RETURNING id, status, error_message;
            """,
            (status, error_message, document_id)
        ).fetchone()

    # Return None if the requested document ID does not exist
    if result is None:
        return None

    return {
        "id": result[0],
        "status": result[1],
        "error_message": result[2]
    }


def store_document_chunks(document_id: int, chunk_records: list[dict]) -> int:

    if not chunk_records:
        raise ValueError("No chunks provided for storage.")

    # Prepare all chunk records before inserting them into PostgreSQL
    records = []

    for chunk in chunk_records:

        embedding = chunk["embedding"]

        if len(embedding) != 1536:
            raise ValueError("Embedding must contain exactly 1536 dimensions.")

        # Convert the embedding list into pgvector's expected string format
        embedding_vector = "[" + ",".join(str(value) for value in embedding) + "]"

        # Convert Python dictionary metadata into JSON for PostgreSQL JSONB
        metadata_json = json.dumps(chunk["metadata"])

        records.append(
            (
                document_id,
                chunk["chunk_index"],
                chunk["page_number"],
                chunk["content"],
                embedding_vector,
                metadata_json
            )
        )

    with get_connection() as connection:

        # Delete previously stored chunks so reprocessing replaces old data
        # Both deletion and insertion happen in one transaction
        connection.execute(
            "DELETE FROM document_chunks WHERE document_id = %s;",
            (document_id,)
        )

        # executemany() belongs to the cursor, not the connection
        with connection.cursor() as cursor:

            cursor.executemany(
                """
                INSERT INTO document_chunks
                (document_id, chunk_index, page_number, content, embedding, metadata)
                VALUES (%s, %s, %s, %s, %s::vector, %s::jsonb);
                """,
                records
            )

    # Return the number of chunks successfully stored
    return len(records)


if __name__ == "__main__":

    # Test database connection
    # with manages the connection context and automatically closes it after the block
    with get_connection() as connection:

        result = connection.execute(
            "SELECT current_database(), current_user;"
        ).fetchone()

        print("Connected successfully!")
        print(f"Database: {result[0]}")
        print(f"User: {result[1]}")

        # Verify that both existing tables are accessible
        tables = connection.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
            AND table_name IN ('documents', 'document_chunks')
            ORDER BY table_name;
            """
        ).fetchall()

        for table in tables:
            print(table[0])

        # Display IDs of all successfully processed documents
        print("Ready document IDs:", get_ready_document_ids())