import pytest

from research_assistant.ingestion import chunk_text


def test_chunking_with_overlap():
    assert chunk_text("abcdefghij", 6, 2) == ["abcdef", "efghij"]


def test_empty_text():
    assert chunk_text("  ", 10, 2) == []


def test_invalid_overlap():
    with pytest.raises(ValueError):
        chunk_text("hello", 5, 5)
