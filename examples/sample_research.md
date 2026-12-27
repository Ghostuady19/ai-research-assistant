# Retrieval-Augmented Generation

Retrieval-Augmented Generation (RAG) combines information retrieval with text generation. Rather than relying only on information encoded in model parameters, a RAG application retrieves relevant passages from an external knowledge source and supplies them as context to a language model.

A typical RAG pipeline includes document loading, text splitting, embedding generation, vector storage, retrieval, optional reranking, and answer generation. Retrieval quality strongly affects answer quality.

RAG can improve traceability because an application can return the documents or passages used to construct an answer. It does not guarantee correctness: retrieved content may be incomplete, outdated, contradictory, or maliciously crafted. Systems should treat retrieved documents as untrusted input and evaluate retrieval and generation separately.

Useful retrieval measures include Recall at k and Mean Reciprocal Rank. Human review can assess factuality, relevance, and citation correctness.
