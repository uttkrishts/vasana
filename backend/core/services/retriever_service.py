from langchain.vectorstores import Chroma
from langchain.embeddings import OpenAIEmbeddings
from langchain.text_splitter import RecursiveCharacterTextSplitter
import uuid

class VectorStoreError(Exception):
    """Custom exception for VectorStore-related errors."""
    pass


class VectorStore:
    """
    VectorStore class for managing document embeddings and similarity search
    using ChromaDB + OpenAI embeddings.

    Supports:
        - Adding documents
        - Searching vectors
        - Filtering search
        - Chunking text internally using a text splitter
    """

    def __init__(self, persist_dir="chroma_db", collection_name="docs"):
        """
        Initialize a persistent ChromaDB vector store.

        Args:
            persist_dir (str): Folder where Chroma DB files are saved.
            collection_name (str): Name of the vector collection.

        Raises:
            VectorStoreError: If initialization fails.
        """
        try:
            self.embeddings = OpenAIEmbeddings(model="text-embedding-3-large")

            self.vectorstore = Chroma(
                collection_name=collection_name,
                embedding_function=self.embeddings,
                persist_directory=persist_dir
            )

            self.text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=2000,
                chunk_overlap=100
            )

        except Exception as e:
            raise VectorStoreError(f"Failed to initialize VectorStore: {e}")

    # -------------------------------------------------
    #            ➕ Add Document
    # -------------------------------------------------
    def add_document(self, text: str, metadata: dict):
        """
        Add a document to the vector store after chunking + embedding.

        Args:
            text (str): Raw document text.
            metadata (dict): Metadata to store with the chunks.

        Returns:
            dict: Number of chunks added.

        Raises:
            VectorStoreError: If chunking or storing fails.
        """
        try:
            if not text or not isinstance(text, str):
                raise ValueError("Document text must be a non-empty string")

            chunks = self.text_splitter.split_text(text)
            if not chunks:
                raise VectorStoreError("Text splitting returned zero chunks")

            ids = [str(uuid.uuid4()) for _ in chunks]

            self.vectorstore.add_texts(
                texts=chunks,
                metadatas=[metadata] * len(chunks),
                ids=ids
            )

            self.vectorstore.persist()

            return {"added_chunks": len(chunks)}

        except Exception as e:
            raise VectorStoreError(f"Failed to add document: {e}")

    # -------------------------------------------------
    #            🔍 Search
    # -------------------------------------------------
    def search(self, query: str, k: int = 5):
        """
        Perform similarity search on the vector index.

        Args:
            query (str): Search query.
            k (int): Number of results to return.

        Returns:
            list: List of similarity search results.

        Raises:
            VectorStoreError: If search fails.
        """
        try:
            if not query:
                raise ValueError("Query cannot be empty")

            return self.vectorstore.similarity_search_with_score(query, k=k)

        except Exception as e:
            raise VectorStoreError(f"Search failed: {e}")

    # -------------------------------------------------
    #            🧪 Filter Search
    # -------------------------------------------------
    def filter(self, query: str, filter_dict: dict):
        """
        Perform similarity search with metadata filtering.

        Args:
            query (str): Search query text.
            filter_dict (dict): Filter conditions for metadata.

        Returns:
            list: Filtered similarity search results.

        Raises:
            VectorStoreError: If filtering fails.
        """
        try:
            if not isinstance(filter_dict, dict):
                raise ValueError("filter_dict must be a dictionary")

            return self.vectorstore.similarity_search_with_score(
                query=query,
                filter=filter_dict
            )

        except Exception as e:
            raise VectorStoreError(f"Filter search failed: {e}")
