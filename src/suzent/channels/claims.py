"""One-time codes that tell Suzent which chat account is the person at the settings page.

The settings UI shows a code, the person sends it to their bot, and the sender
is allowed. The codes live outside ``SocialBrain`` because saving the settings
replaces it while a code is being shown.
"""

from __future__ import annotations

import secrets
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

CLAIM_TTL_SECONDS = 600
# No characters that are easily mistaken for each other.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 10


@dataclass
class Claim:
    platform: str
    credential: tuple[str, str] = field(repr=False)
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    code: str = field(
        default_factory=lambda: "".join(
            secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH)
        ),
        repr=False,
    )
    expires_at: float = field(default_factory=lambda: time.time() + CLAIM_TTL_SECONDS)
    user_id: str | None = None

    @property
    def expired(self) -> bool:
        return self.user_id is None and time.time() >= self.expires_at

    def is_for(self, channel_config: Mapping[str, Any]) -> bool:
        """Whether a channel runs the bot this code was shown for."""
        key, value = self.credential
        return channel_config.get(key) == value


class ClaimRegistry:
    def __init__(self) -> None:
        self._claims: dict[str, Claim] = {}

    def create(self, platform: str, credential: tuple[str, str]) -> Claim:
        """Start a claim, replacing any earlier one for the platform."""
        self._claims = {
            key: claim
            for key, claim in self._claims.items()
            if claim.platform != platform
        }
        claim = Claim(platform, credential)
        self._claims[claim.id] = claim
        return claim

    def get(self, claim_id: str) -> Claim | None:
        return self._claims.get(claim_id)

    def find(self, platform: str, text: str) -> Claim | None:
        """The open claim whose code is ``text``, alone or from Telegram's start button."""
        code = text.strip().removeprefix("/start ").strip().upper()
        for claim in self._claims.values():
            if (
                claim.platform == platform
                and claim.user_id is None
                and not claim.expired
                and secrets.compare_digest(claim.code.encode(), code.encode())
            ):
                return claim
        return None


claims = ClaimRegistry()
