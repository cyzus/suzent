from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Literal

from pydantic import BaseModel, Field, PrivateAttr

type ExplanationStream = Callable[[], AsyncIterator[str]]


class AutoClassificationResult(BaseModel):
    should_block: bool
    reason: str = Field(
        description=(
            "Shown to the user: one or two sentences in the language of the "
            "user's latest request, with tool names and arguments verbatim."
        )
    )
    confidence: Literal["low", "medium", "high"]
    risk_categories: list[str] = Field(default_factory=list)
    reviewer_model: str | None = None
    # Not part of the schema the reviewer model fills in.
    _explanation: ExplanationStream | None = PrivateAttr(default=None)

    @property
    def explanation(self) -> ExplanationStream | None:
        """Streams the full reason for a flagged action, still to be written."""
        return self._explanation

    @explanation.setter
    def explanation(self, stream: ExplanationStream | None) -> None:
        self._explanation = stream
