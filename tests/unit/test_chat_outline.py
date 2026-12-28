from suzent.routes.chat_routes import _build_earlier_outline


def test_outline_has_one_entry_per_turn_keyed_by_raw_end_index() -> None:
    messages = [
        {"role": "user", "content": "First question", "timestamp": "t1"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "a"}]},
        {"role": "tool", "content": "tool output"},
        {"role": "assistant", "content": "Final answer"},
        {"role": "user", "content": "   "},
        {"role": "system_triggered", "content": "Heartbeat ran"},
        {
            "role": "user",
            "content": [{"type": "text", "text": "Second"}],
            "images": [{}],
        },
    ]

    outline = _build_earlier_outline(messages)

    assert outline == [
        {
            "index": 1,
            "text": "First question",
            "timestamp": "t1",
            "role": "user",
            "reply": "Final answer",
        },
        {"index": 6, "text": "Heartbeat ran", "role": "trigger"},
        {"index": 7, "text": "Second", "role": "user", "images": 1},
    ]


def test_outline_keeps_an_opening_assistant_message() -> None:
    outline = _build_earlier_outline([{"role": "assistant", "content": "Hello"}])

    assert outline == [{"index": 1, "text": "Hello", "role": "assistant"}]


def test_outline_dates_an_undated_user_turn_by_its_reply():
    outline = _build_earlier_outline(
        [
            {"role": "user", "content": "ship it"},
            {
                "role": "assistant",
                "content": "done",
                "timestamp": "2026-12-24T09:00:00Z",
            },
            {
                "role": "assistant",
                "content": "all green",
                "timestamp": "2026-12-24T09:05:00Z",
            },
        ]
    )

    assert outline[0]["timestamp"] == "2026-12-24T09:00:00Z"
