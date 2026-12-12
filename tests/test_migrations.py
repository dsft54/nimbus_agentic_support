from pathlib import Path


def test_pgvector_extension_precedes_vector_tables() -> None:
    source = Path(
        "alembic/versions/da502543f600_add_versioned_long_term_memory.py"
    ).read_text(encoding="utf-8")
    create_extension = "op.execute('CREATE EXTENSION IF NOT EXISTS vector')"

    assert create_extension in source
    assert source.index(create_extension) < source.index(
        "op.create_table('memory_embeddings'"
    )
