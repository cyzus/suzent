from suzent.database import generate_chat_title


def test_title_skips_a_leading_quote() -> None:
    assert (
        generate_chat_title("> First step.\n> Second step.\n\nWhy two steps?")
        == "Why two steps?"
    )


def test_title_falls_back_to_quoted_text_without_markers() -> None:
    assert generate_chat_title("> Only a quote") == "Only a quote"


def test_title_collapses_whitespace_and_truncates() -> None:
    assert generate_chat_title("a\n  b") == "a b"
    assert generate_chat_title("x" * 60) == "x" * 47 + "..."
