"""BIP-39 recovery phrases for 32-byte seeds.

The English wordlist is the standard BIP-39 list (sha256
2f5eed53a4727b4bf8880d8f3f199efc90e58503646d9ff8eff3a2ed3b24dbda), so a
phrase written here restores in enoxian and in any BIP-39 tool.
"""

from __future__ import annotations

import hashlib
from functools import cache
from pathlib import Path

SEED_BYTES = 32
PHRASE_WORDS = 24


class PhraseError(ValueError):
    """The words are not a valid 24-word recovery phrase."""


@cache
def wordlist() -> tuple[str, ...]:
    words = tuple(
        Path(__file__).with_name("bip39_english.txt").read_text("utf-8").split()
    )
    if len(words) != 2048:
        raise RuntimeError("The BIP-39 wordlist is damaged")
    return words


def seed_to_phrase(seed: bytes) -> str:
    if len(seed) != SEED_BYTES:
        raise ValueError("A recovery phrase encodes exactly 32 bytes")
    checksum = hashlib.sha256(seed).digest()[0]
    bits = (int.from_bytes(seed, "big") << 8) | checksum
    words = wordlist()
    return " ".join(
        words[(bits >> (11 * (PHRASE_WORDS - 1 - i))) & 0x7FF]
        for i in range(PHRASE_WORDS)
    )


def phrase_to_seed(phrase: str) -> bytes:
    words = phrase.lower().split()
    if len(words) != PHRASE_WORDS:
        raise PhraseError(f"Expected {PHRASE_WORDS} words, got {len(words)}")
    index = {word: i for i, word in enumerate(wordlist())}
    bits = 0
    for word in words:
        if word not in index:
            raise PhraseError(f"'{word}' is not a recovery phrase word")
        bits = (bits << 11) | index[word]
    seed = (bits >> 8).to_bytes(SEED_BYTES, "big")
    if bits & 0xFF != hashlib.sha256(seed).digest()[0]:
        raise PhraseError("The words are in the wrong order or one is mistyped")
    return seed
