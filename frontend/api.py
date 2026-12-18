import os
import requests


API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000")


def handle_response(response):

    try:
        response.raise_for_status()

    except requests.HTTPError as error:
        # Extract the error message returned by FastAPI
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text

        raise RuntimeError(detail) from error

    return response.json()


def list_documents():

    response = requests.get(
        f"{API_BASE_URL}/documents/",
        timeout=30
    )

    return handle_response(response)


def upload_document(uploaded_file):

    # Send the PDF as multipart form data, just like Swagger UI
    files = {
        "file": (
            uploaded_file.name,
            uploaded_file.getvalue(),
            uploaded_file.type or "application/pdf"
        )
    }

    response = requests.post(
        f"{API_BASE_URL}/documents/upload",
        files=files,
        timeout=120
    )

    return handle_response(response)


def process_document(document_id: int):

    response = requests.post(
        f"{API_BASE_URL}/documents/{document_id}/process",
        timeout=300
    )

    return handle_response(response)


def delete_document(document_id: int):

    response = requests.delete(
        f"{API_BASE_URL}/documents/{document_id}",
        timeout=60
    )

    return handle_response(response)


def query_documents(question: str):

    response = requests.post(
        f"{API_BASE_URL}/query/",
        json={"question": question},
        timeout=120
    )

    return handle_response(response)