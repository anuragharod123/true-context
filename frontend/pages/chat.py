import streamlit as st

from api import query_documents


st.title("Chat with Documents")
st.caption("Ask questions across all your processed documents.")


# Maintain chat history across Streamlit reruns and page navigation
if "messages" not in st.session_state:
    st.session_state["messages"] = []


# Clear conversation history
if st.button("Clear Chat"):
    st.session_state["messages"] = []
    st.rerun()


# Display existing conversation
for message in st.session_state["messages"]:

    with st.chat_message(message["role"]):

        st.markdown(message["content"])

        # Display source information for assistant responses
        if message["role"] == "assistant" and message.get("sources"):

            with st.expander("Sources"):

                for index, source in enumerate(message["sources"], start=1):

                    st.write(
                        f"{index}. **{source['filename']}** "
                        f"| Page: {source['page_number']} "
                        f"| Chunk: {source['chunk_index']}"
                    )


# Accept a new question from the user
question = st.chat_input("Ask something about your documents...")

if question:

    # Display and save the user's question
    st.session_state["messages"].append({
        "role": "user",
        "content": question
    })

    with st.chat_message("user"):
        st.markdown(question)

    # Get the answer from our FastAPI RAG backend
    with st.chat_message("assistant"):

        with st.spinner("Searching documents and generating answer..."):

            try:
                result = query_documents(question)

                answer = result["answer"]
                sources = result.get("sources", [])

                st.markdown(answer)

                # Display sources used to generate the answer
                if sources:

                    with st.expander("Sources"):

                        for index, source in enumerate(sources, start=1):

                            st.write(
                                f"{index}. **{source['filename']}** "
                                f"| Page: {source['page_number']} "
                                f"| Chunk: {source['chunk_index']}"
                            )

                # Save the assistant response and its sources
                st.session_state["messages"].append({
                    "role": "assistant",
                    "content": answer,
                    "sources": sources
                })

            except Exception as error:

                error_message = str(error)

                st.error(error_message)

                st.session_state["messages"].append({
                    "role": "assistant",
                    "content": f"Error: {error_message}",
                    "sources": []
                })