import json

from suzent.core.file_tool_contents import omit_file_contents


def _edit_part(metadata: dict) -> dict:
    return {
        "type": "tool",
        "toolName": "edit_file",
        "toolCallId": "call-1",
        "args": "{}",
        "output": json.dumps(
            {"success": True, "message": "Replaced 1", "metadata": metadata}
        ),
    }


def test_drops_file_snapshots_and_keeps_the_rest_of_the_result() -> None:
    part = _edit_part(
        {
            "file_path": "a.py",
            "added_lines": 2,
            "removed_lines": 1,
            "old_content": "before",
            "new_content": "after",
        }
    )

    [message] = omit_file_contents([{"role": "assistant", "parts": [part]}])

    output = json.loads(message["parts"][0]["output"])
    assert output["success"] is True
    assert output["message"] == "Replaced 1"
    assert output["metadata"] == {
        "file_path": "a.py",
        "added_lines": 2,
        "removed_lines": 1,
        "contents_omitted": True,
    }


def test_leaves_the_input_untouched() -> None:
    part = _edit_part({"old_content": "before", "new_content": "after"})
    original_output = part["output"]
    messages = [{"role": "assistant", "parts": [part]}]

    omit_file_contents(messages)

    assert messages[0]["parts"][0]["output"] == original_output


def test_returns_messages_without_snapshots_as_they_are() -> None:
    text = {"type": "text", "text": 'mentions "old_content" in prose'}
    plain = {
        "type": "tool",
        "toolName": "run_command",
        "output": 'not json but says "new_content"',
    }
    no_snapshot = _edit_part({"file_path": "a.py"})
    messages = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "parts": [text, plain, no_snapshot]},
    ]

    result = omit_file_contents(messages)

    assert result[0] is messages[0]
    assert result[1] is messages[1]


def test_handles_a_result_stored_as_an_object() -> None:
    part = {
        "type": "tool",
        "toolName": "write_file",
        "output": {"success": True, "metadata": {"old_content": "x"}},
    }

    [message] = omit_file_contents([{"role": "assistant", "parts": [part]}])

    assert message["parts"][0]["output"] == {
        "success": True,
        "metadata": {"contents_omitted": True},
    }
