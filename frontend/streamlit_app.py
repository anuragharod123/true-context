import streamlit as st


st.set_page_config(
    page_title="TrueContext",
    page_icon="📚",
    layout="wide"
)


# Application branding displayed in the sidebar
st.sidebar.title("TrueContext 📚")
st.sidebar.caption("Chat with your documents")


# Define the two pages of our application
manage_documents_page = st.Page(
    "pages/upload_delete.py",
    title="Manage Documents",
    icon=":material/folder_managed:",
    default=True
)

chat_page = st.Page(
    "pages/chat.py",
    title="Chat with Documents",
    icon=":material/chat:"
)


# Register both pages and display navigation in the sidebar
navigation = st.navigation([
    manage_documents_page,
    chat_page
])


# Run the page selected by the user
navigation.run()