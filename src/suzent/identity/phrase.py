"""BIP-39 recovery phrases for 32-byte seeds.

The encoding is specified and implemented in ``suzent_identity`` (the open
Suzent Identity package), so a phrase written here restores in enoxian, in
any BIP-39 tool, and in any program that uses that package.
"""

from __future__ import annotations

from suzent_identity import PhraseError, phrase_to_seed, seed_to_phrase
from suzent_identity.phrase import PHRASE_WORDS, SEED_BYTES

__all__ = [
    "PHRASE_WORDS",
    "SEED_BYTES",
    "PhraseError",
    "phrase_to_seed",
    "seed_to_phrase",
]
