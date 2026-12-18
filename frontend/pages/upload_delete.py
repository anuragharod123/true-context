import streamlit as st

from api import upload_document, process_document, list_documents, delete_document


st.title("Manage Documents")
st.caption("Upload, process and manage your PDF documents.")


# Display success or error notifications after page refresh
if "document_notice" in st.session_state:

    notice = st.session_state.pop("document_notice")
    notice_type = st.session_state.pop("document_notice_type", "success")

    if notice_type == "error":
        st.error(notice)
    else:
        st.success(notice)


# PDF upload section
st.subheader("Upload PDF")

uploaded_file = st.file_uploader(
    "Choose a PDF file",
    type=["pdf"],
    accept_multiple_files=False
)

if st.button("Upload and Process", disabled=uploaded_file is None):

    try:
        with st.spinner("Uploading PDF to S3..."):

            # Upload PDF and save its metadata in PostgreSQL
            upload_result = upload_document(uploaded_file)

        document_id = upload_result["document_id"]

        with st.spinner("Processing document and generating embeddings..."):

            # Trigger the RAG ingestion pipeline
            process_result = process_document(document_id)

        st.session_state["document_notice"] = (
            f"{process_result['filename']} uploaded and processed successfully. "
            f"{process_result['chunks_stored']} chunks stored."
        )

        st.session_state["document_notice_type"] = "success"

    except Exception as error:

        st.session_state["document_notice"] = f"Operation failed: {error}"
        st.session_state["document_notice_type"] = "error"

    st.rerun()


st.divider()


# Display all uploaded documents
st.subheader("Your Documents")

if st.button("Refresh Documents"):
    st.rerun()


try:
    documents_response = list_documents()
    documents = documents_response["documents"]

    if not documents:
        st.info("No documents uploaded yet.")

    else:
        st.caption(f"Total documents: {len(documents)}")

        for document in documents:

            document_id = document["id"]

            with st.container(border=True):

                col1, col2 = st.columns([5, 1])

                with col1:
                    st.write(f"**{document['filename']}**")
                    st.caption(
                        f"ID: {document_id} | "
                        f"Size: {document['file_size_bytes'] / 1024:.2f} KB"
                    )

                with col2:
                    status = document["status"]

                    if status == "ready":
                        st.success(status)

                    elif status == "processing":
                        st.info(status)

                    elif status == "failed":
                        st.error(status)

                    else:
                        st.warning(status)

                # Ask for confirmation before deleting a document
                if st.button("Delete", key=f"delete_{document_id}"):
                    st.session_state["confirm_delete_id"] = document_id
                    st.rerun()

                if st.session_state.get("confirm_delete_id") == document_id:

                    st.warning(
                        f"Delete {document['filename']}? "
                        "Its original PDF and associated chunks will be deleted."
                    )

                    confirm_col, cancel_col = st.columns(2)

                    with confirm_col:

                        if st.button(
                            "Confirm Delete",
                            key=f"confirm_{document_id}",
                            type="primary"
                        ):

                            try:
                                delete_document(document_id)

                                st.session_state.pop("confirm_delete_id", None)

                                st.session_state["document_notice"] = (
                                    f"{document['filename']} deleted successfully."
                                )

                                st.session_state["document_notice_type"] = "success"

                            except Exception as error:

                                st.session_state["document_notice"] = (
                                    f"Deletion failed: {error}"
                                )

                                st.session_state["document_notice_type"] = "error"

                            st.rerun()

                    with cancel_col:

                        if st.button("Cancel", key=f"cancel_{document_id}"):
                            st.session_state.pop("confirm_delete_id", None)
                            st.rerun()

except Exception as error:
    st.error(f"Failed to load documents: {error}")