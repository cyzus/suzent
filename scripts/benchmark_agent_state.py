"""Time one turn's agent-state round trip on a large chat, in a temporary database.

A turn restores the history, checkpoints it after a tool batch, commits the
turn-end snapshot and finalizes it in post-processing. This times each step on
a synthetic history, or on a copy of an existing chat log given with ``--log``
(the log and the media it references are copied into the temporary folder;
the original is only read).

Run it with PYTHONPATH pointing at the source revision to measure, for example
a ``git worktree`` of ``main`` for the before numbers. Both revisions work.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import statistics
import tempfile
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

_MEDIA_REF = re.compile(rb'"\$media"\s*:\s*"([0-9a-f]{64})"')


def synthetic_history(turns: int) -> list:
    from pydantic_ai.messages import (
        ModelRequest,
        ModelResponse,
        RequestUsage,
        TextPart,
        ToolCallPart,
        ToolReturnPart,
        UserPromptPart,
    )

    messages: list = []
    for index in range(turns):
        call_id = f"call-{index}"
        output = ("line of tool output\n" * (6000 if index % 10 == 0 else 300))[
            : 120_000 if index % 10 == 0 else 6_000
        ]
        messages += [
            ModelRequest(parts=[UserPromptPart(f"Question {index} " + "q" * 500)]),
            ModelResponse(
                parts=[
                    TextPart("Thinking it over " + "t" * 800),
                    ToolCallPart(
                        "run_command", {"command": f"ls -la {index}"}, call_id
                    ),
                ],
                model_name="benchmark",
                usage=RequestUsage(input_tokens=1000, output_tokens=100),
            ),
            ModelRequest(parts=[ToolReturnPart("run_command", output, call_id)]),
            ModelResponse(
                parts=[TextPart(f"Answer {index} " + "a" * 1500)],
                model_name="benchmark",
            ),
        ]
    return messages


def logged_history(log: Path, directory: Path) -> list:
    """Copy *log* and its media into *directory*, then fold its history."""
    from pydantic_ai.messages import ModelMessagesTypeAdapter
    from suzent.database.chat_log import ChatEventLog

    root = directory / "source"
    (root / ".media").mkdir(parents=True)
    data = log.read_bytes()
    (root / "source.jsonl").write_bytes(data)
    for digest in set(_MEDIA_REF.findall(data)):
        name = digest.decode()
        source = log.parent / ".media" / name
        if source.exists():
            shutil.copyfile(source, root / ".media" / name)
    projection, _ = ChatEventLog(root).fold("source")
    if projection is None or projection["state"]["kind"] != "json":
        raise SystemExit(f"{log} holds no JSON agent state")
    return ModelMessagesTypeAdapter.validate_python(projection["state"]["history"])


def tool_batch(index: int) -> list:
    from pydantic_ai.messages import ModelRequest, ModelResponse, ToolCallPart
    from pydantic_ai.messages import ToolReturnPart

    call_id = f"bench-{index}"
    return [
        ModelResponse(
            parts=[ToolCallPart("read_file", {"path": f"f{index}.py"}, call_id)],
            model_name="benchmark",
        ),
        ModelRequest(parts=[ToolReturnPart("read_file", "x = 1\n" * 4000, call_id)]),
    ]


def final_answer(index: int) -> Any:
    from pydantic_ai.messages import ModelResponse, TextPart

    return ModelResponse(
        parts=[TextPart(f"Done with step {index}.")], model_name="benchmark"
    )


async def measure(messages: list, repeats: int, directory: Path) -> dict:
    from suzent.core import agent_serializer
    from suzent.core.chat_processor import ChatProcessor
    from suzent.database import ChatDatabase

    tail_saves = hasattr(agent_serializer, "dump_state")
    database = ChatDatabase(str(directory / "benchmark.db"))
    log_root = database.chat_log.root
    state = agent_serializer.serialize_state(messages, model_id="benchmark")
    chat_id = database.create_chat(
        title="Agent state benchmark", messages=[], config={}, agent_state=state
    )

    def restore() -> list:
        if tail_saves:
            chat = database.get_chat(chat_id, dumped_state=True)
            restored = agent_serializer.deserialize_state(
                chat.agent_state, chat_id=chat_id
            )
        else:
            chat = database.get_chat(chat_id)
            restored = agent_serializer.deserialize_state(chat.agent_state)
        return restored["message_history"]

    def checkpoint(history: list) -> None:
        if tail_saves:
            value = agent_serializer.dump_state(
                history, model_id="benchmark", chat_id=chat_id
            )
        else:
            value = agent_serializer.serialize_state(history, model_id="benchmark")
        database.update_chat(chat_id, agent_state=value)

    samples: dict[str, list[float]] = {
        "restore_ms": [],
        "checkpoint_ms": [],
        "snapshot_ms": [],
        "finalize_ms": [],
        "turn_ms": [],
        "log_kib_per_turn": [],
    }
    try:
        with (
            patch("suzent.core.chat_processor.get_database", return_value=database),
            patch("suzent.database.get_database", return_value=database),
        ):
            processor = ChatProcessor()
            # One untimed turn warms the log cache, as a running app has it.
            restore()
            for index in range(repeats):
                size_before = database.chat_log.stat(chat_id)[0]
                started = time.perf_counter()
                history = restore()
                restored = time.perf_counter()
                history = history + tool_batch(index)
                checkpoint(history)
                checkpointed = time.perf_counter()
                history = history + [final_answer(index)]
                revision = await processor._persist_agent_state_snapshot(
                    chat_id, history, "benchmark", []
                )
                snapshotted = time.perf_counter()
                await processor._persist_state(
                    chat_id,
                    history,
                    "benchmark",
                    [],
                    "question",
                    "answer",
                    expected_revision=revision,
                    display_run_id="benchmark",
                )
                finished = time.perf_counter()
                samples["restore_ms"].append((restored - started) * 1000)
                samples["checkpoint_ms"].append((checkpointed - restored) * 1000)
                samples["snapshot_ms"].append((snapshotted - checkpointed) * 1000)
                samples["finalize_ms"].append((finished - snapshotted) * 1000)
                samples["turn_ms"].append((finished - started) * 1000)
                samples["log_kib_per_turn"].append(
                    (database.chat_log.stat(chat_id)[0] - size_before) / 1024
                )
            check = restore()
            assert len(check) == len(messages) + 3 * repeats, len(check)
    finally:
        database.engine.dispose()
    return {
        "revision": "tail saves" if tail_saves else "whole-state bytes",
        "history_messages": len(messages),
        "state_mib": round(len(state) / 2**20, 1),
        "log_root": str(log_root),
        "repeats": repeats,
        **{key: round(statistics.median(values), 1) for key, values in samples.items()},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--turns", type=int, default=600)
    parser.add_argument("--log", type=Path, help="chat log to copy and measure")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="suzent-agent-state-benchmark-") as temp:
        directory = Path(temp)
        os.environ["SUZENT_DATA_DIR"] = str(directory)
        os.environ["CHATS_DB_PATH"] = str(directory / "default.db")
        os.environ["SUZENT_USER_CONFIG_PATH"] = str(directory / "config.yaml")
        messages = (
            logged_history(args.log, directory)
            if args.log
            else synthetic_history(args.turns)
        )
        result = asyncio.run(measure(messages, args.repeats, directory))
    result.pop("log_root")
    text = json.dumps(result, indent=2)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
