from suzent.core.citation_codec import (
    CitationStreamRenderer,
    namespace_sources,
    render_citations_plain_text,
    rewrite_citation_ids,
    strip_citation_markers,
    truncate_citation_text,
)


SOURCES = [
    {
        "id": "t0_src_1",
        "type": "webpage",
        "title": "Example",
        "url": "https://example.com/source",
    }
]


def test_renders_every_supported_marker_without_protocol_glyphs():
    variants = (
        "Fact\ue200cite\ue202t0_src_1\ue201.",
        "Fact [[cite:t0_src_1]].",
        "Fact\ufffccite\ufffct0_src_1\ufffc.",
        "Fact cite:t0_src_1.",
    )

    for text in variants:
        rendered = render_citations_plain_text(text, SOURCES)
        assert "Fact [1]." in rendered
        assert "[1] Example — https://example.com/source" in rendered
        assert "\ue200" not in rendered
        assert "\ue201" not in rendered
        assert "\ue202" not in rendered
        assert "\ufffc" not in rendered


def test_namespaces_colliding_subagent_source_ids_and_rewrites_markers():
    first_sources, first_map = namespace_sources(SOURCES, "sub-a")
    second_sources, _ = namespace_sources(SOURCES, "sub-b")

    assert first_sources[0]["id"] == "sa_sub_a_src_1"
    assert second_sources[0]["id"] == "sa_sub_b_src_1"
    assert (
        rewrite_citation_ids("Fact\ue200cite\ue202t0_src_1\ue201.", first_map)
        == "Fact[[cite:sa_sub_a_src_1]]."
    )


def test_truncation_never_leaves_a_partial_marker():
    text = "A" * 20 + "\ue200cite\ue202t0_src_1\ue201" + "tail"
    truncated = truncate_citation_text(text, 25)

    assert truncated.endswith("…")
    assert "\ue200" not in truncated


def test_stream_renderer_handles_marker_split_at_every_boundary():
    text = "Fact\ue200cite\ue202t0_src_1\ue201."
    for boundary in range(1, len(text)):
        renderer = CitationStreamRenderer()
        renderer.add_sources(SOURCES)
        output = renderer.feed(text[:boundary])
        output += renderer.feed(text[boundary:])
        output += renderer.finish()

        assert output == (
            "Fact [1].\n\nSources:\n[1] Example — https://example.com/source"
        )


def test_stream_renderer_holds_split_ascii_opener():
    renderer = CitationStreamRenderer()
    renderer.add_sources(SOURCES)

    output = renderer.feed("Fact [")
    output += renderer.feed("[cite:t0_src_1]].")
    output += renderer.finish()

    assert output.startswith("Fact [1].")
    assert "[[cite" not in output


def test_malformed_marker_never_leaks_reserved_delimiters():
    rendered = render_citations_plain_text("Fact\ue200cite\ue202broken")

    assert "\ue200" not in rendered
    assert "\ue202" not in rendered


def test_stream_renderer_buffers_loose_citations_at_every_boundary() -> None:
    for marker in ("cite:t0_src_1", "cite-t0_src_1", "cite:t0_src_1, t0_src_12"):
        for tail in ("", ". More"):
            text = f"Fact {marker}{tail}"
            expected = render_citations_plain_text(text, SOURCES)
            for boundary in range(1, len(text)):
                renderer = CitationStreamRenderer()
                renderer.add_sources(SOURCES)
                output = renderer.feed(text[:boundary])
                output += renderer.feed(text[boundary:])
                output += renderer.finish()
                assert output == expected
            renderer = CitationStreamRenderer()
            renderer.add_sources(SOURCES)
            output = "".join(renderer.feed(char) for char in text)
            assert output + renderer.finish() == expected


def test_stream_renderer_preserves_words_resembling_loose_citations() -> None:
    for text in ("c", "ci", "cit", "cite", "cite: example", "A city with citrus."):
        renderer = CitationStreamRenderer()
        output = "".join(renderer.feed(char) for char in text)
        assert output + renderer.finish() == text


def test_unknown_markers_never_emit_source_unavailable() -> None:
    assert (
        render_citations_plain_text("Fact\ue200cite\ue202t10_src_70\ue201.") == "Fact."
    )
    assert render_citations_plain_text("Fact [[cite:t10_src_70]].") == "Fact ."
    assert (
        render_citations_plain_text("Fact\ufffccite\ufffct10_src_70\ufffc.") == "Fact."
    )
    assert (
        render_citations_plain_text("See cite:t10_src_70 in logs.")
        == "See cite:t10_src_70 in logs."
    )

    mixed = render_citations_plain_text(
        "Fact\ue200cite\ue202t0_src_1\ue202t10_src_70\ue201.", SOURCES
    )
    assert mixed == ("Fact [1].\n\nSources:\n[1] Example — https://example.com/source")
    assert "Source unavailable" not in mixed


def test_code_spans_and_fenced_blocks_preserve_citation_syntax() -> None:
    inline = "Use `[[cite:t0_src_1]]` or `cite:t0_src_1`, then cite\ue200cite\ue202t0_src_1\ue201."
    rendered = render_citations_plain_text(inline, SOURCES)
    assert rendered == (
        "Use `[[cite:t0_src_1]]` or `cite:t0_src_1`, then cite [1].\n\n"
        "Sources:\n[1] Example — https://example.com/source"
    )

    fenced = "```md\n[[cite:t0_src_1]]\ncite:t0_src_1\n```\nReal [[cite:t0_src_1]]."
    rendered_fenced = render_citations_plain_text(fenced, SOURCES)
    assert rendered_fenced == (
        "```md\n[[cite:t0_src_1]]\ncite:t0_src_1\n```\nReal [1].\n\n"
        "Sources:\n[1] Example — https://example.com/source"
    )

    # Unknown PUA inside backticks must never leak raw PUA or emit Source unavailable.
    docs_example = (
        "Markers like `\ue200cite\ue202t10_src_70\ue201` / "
        "`[[cite:t10_src_70]]` / `cite:t10_src_70`."
    )
    rendered_docs = render_citations_plain_text(docs_example)
    assert "`[[cite:t10_src_70]]`" in rendered_docs
    assert "`cite:t10_src_70`" in rendered_docs
    assert "Source unavailable" not in rendered_docs
    assert "\ue200" not in rendered_docs
    assert "\ue201" not in rendered_docs
    assert "\ue202" not in rendered_docs


def test_stream_renderer_preserves_code_spans_and_drops_unknown_markers() -> None:
    text = (
        "Markers: `\ue200cite\ue202t10_src_70\ue201` / "
        "`[[cite:t10_src_70]]` / `cite:t10_src_70`. "
        "Known\ue200cite\ue202t0_src_1\ue201."
    )
    expected = render_citations_plain_text(text, SOURCES)
    renderer = CitationStreamRenderer()
    renderer.add_sources(SOURCES)
    output = "".join(renderer.feed(ch) for ch in text) + renderer.finish()
    assert output == expected
    assert "Source unavailable" not in output


def test_stream_renderer_keeps_tail_if_source_arrives_after_marker_passed() -> None:
    renderer = CitationStreamRenderer()
    out = renderer.feed("Fact\ue200cite\ue202t0_src_1\ue201. More")
    renderer.add_sources(SOURCES)
    out += renderer.feed(" text.")
    out += renderer.finish()
    assert out == "Fact. More text."
    assert "Source unavailable" not in out


def test_strip_citation_markers_for_notifications_and_previews() -> None:
    text = (
        "The record is 40.3C \ue200cite\ue202t10_src_70\ue201, "
        "confirmed [[cite:t10_src_71]], see [t10_src_72] and cite:t10_src_73 "
        "plus citet10_src_74\ufffccite\ufffct10_src_75\ufffc."
    )
    cleaned = strip_citation_markers(text)
    assert cleaned == "The record is 40.3C, confirmed, see and plus."
    assert "src_" not in cleaned
    assert "\ue200" not in cleaned
    assert "\ufffc" not in cleaned

    # Truncated partial marker at end is removed cleanly.
    assert strip_citation_markers("Finished report \ue200cite\ue202t10_src_") == (
        "Finished report"
    )
    # Code examples stay intact while protocol glyphs are still stripped.
    assert strip_citation_markers("Syntax `[[cite:t10_src_70]]` ok") == (
        "Syntax `[[cite:t10_src_70]]` ok"
    )
