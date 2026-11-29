import json

from suzent.mobile.compact import MAX_TOOL_TEXT, compact_for_phone
from suzent.mobile.media import with_media


def _tool(name: str, args: str = "{}", output: str = "") -> dict:
    return {
        "type": "tool",
        "toolName": name,
        "toolCallId": "c1",
        "args": args,
        "output": output,
    }


def test_small_tool_text_is_unchanged() -> None:
    part = _tool(
        "read_file", json.dumps({"path": "a.txt"}), json.dumps({"success": True})
    )
    [message] = compact_for_phone([{"role": "assistant", "parts": [part]}])
    assert message["parts"][0] == part


def test_large_json_output_stays_parseable_with_its_status() -> None:
    output = json.dumps({"success": False, "error": "boom", "stdout": "x" * 200_000})
    [message] = compact_for_phone(
        [{"role": "assistant", "parts": [_tool("run_command", output=output)]}]
    )
    compacted = message["parts"][0]["output"]
    assert len(compacted) <= MAX_TOOL_TEXT
    value = json.loads(compacted)
    assert value["success"] is False and value["error"] == "boom"


def test_many_small_values_keep_the_keys_results_are_read_by() -> None:
    output = json.dumps(
        {
            "success": True,
            "message": "done",
            "rows": [str(i) * 20 for i in range(5_000)],
        }
    )
    [message] = compact_for_phone(
        [{"role": "assistant", "parts": [_tool("grep_search", output=output)]}]
    )
    value = json.loads(message["parts"][0]["output"])
    assert value == {"success": True, "message": "done"}


def test_large_args_keep_the_path_the_label_shows() -> None:
    args = json.dumps({"path": "src/app.py", "content": "y" * 100_000})
    [message] = compact_for_phone(
        [{"role": "assistant", "parts": [_tool("write_file", args=args)]}]
    )
    assert json.loads(message["parts"][0]["args"])["path"] == "src/app.py"


def test_plain_text_output_is_shortened() -> None:
    [message] = compact_for_phone(
        [{"role": "assistant", "parts": [_tool("webpage_fetch", output="z" * 50_000)]}]
    )
    output = message["parts"][0]["output"]
    assert output.startswith("z" * 100) and output.endswith("more characters]")
    assert len(output) < 50_000


def test_double_encoded_output_stays_a_json_string() -> None:
    inner = json.dumps({"success": True, "body": "q" * 50_000})
    [message] = compact_for_phone(
        [
            {
                "role": "assistant",
                "parts": [_tool("browser_action", output=json.dumps(inner))],
            }
        ]
    )
    assert json.loads(json.loads(message["parts"][0]["output"]))["success"] is True


def test_regent_message_results_stay_whole() -> None:
    output = json.dumps(
        {"success": True, "metadata": {"regent_messages": ["w" * 20_000]}}
    )
    part = _tool("send_message", output=output)
    [message] = compact_for_phone([{"role": "assistant", "parts": [part]}])
    assert message["parts"][0]["output"] == output


def test_desktop_only_fields_are_dropped() -> None:
    message = {
        "role": "user",
        "content": "hi",
        "files": [
            {
                "filename": "a.png",
                "mime_type": "image/png",
                "preview_data": "AAAA" * 10_000,
            }
        ],
        "file_changes": [{"path": "a", "diff": "+" * 10_000}],
    }
    [compacted] = compact_for_phone([message])
    assert compacted["files"] == [{"filename": "a.png", "mime_type": "image/png"}]
    assert "file_changes" not in compacted


def test_media_found_before_trimming_survives() -> None:
    output = json.dumps(
        {
            "success": True,
            "metadata": {"saved_paths": ["/tmp/out.png"]},
            "log": "l" * 100_000,
        }
    )
    [message] = compact_for_phone(
        with_media(
            [{"role": "assistant", "parts": [_tool("generate_image", output=output)]}]
        )
    )
    assert message["parts"][0]["media"][0]["kind"] == "image"


def test_shortened_calls_are_marked_for_fetching_in_full() -> None:
    small = _tool("read_file", output=json.dumps({"success": True}))
    large = _tool("run_command", output="z" * 50_000)
    [message] = compact_for_phone([{"role": "assistant", "parts": [small, large]}])
    assert "truncated" not in message["parts"][0]
    assert message["parts"][1]["truncated"] is True
