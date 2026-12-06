from functools import lru_cache

from sentence_transformers import SentenceTransformer

MODEL_NAME = "intfloat/multilingual-e5-small"
EMBEDDING_DIMENSIONS = 384


@lru_cache(maxsize=1)
def get_embedding_model() -> SentenceTransformer:
    return SentenceTransformer(MODEL_NAME, device="cpu")


def encode_text(text: str, prefix: str) -> list[float]:
    normalized_text = text.strip()
    if not normalized_text:
        raise ValueError("Cannot embed empty text")

    vector = get_embedding_model().encode(
        f"{prefix}{normalized_text}",
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    result = [float(value) for value in vector.tolist()]

    if len(result) != EMBEDDING_DIMENSIONS:
        raise ValueError("Unexpected embedding dimensions")

    return result


def embed_query(text: str) -> list[float]:
    return encode_text(text, "query: ")


def embed_passage(text: str) -> list[float]:
    return encode_text(text, "passage: ")
