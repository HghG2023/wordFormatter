from __future__ import annotations

import hashlib
import re
from typing import Iterable


_AUTHORIZED_WHITESPACE = re.compile(r"[ \t\r\n\u3000]+")


def sha256_text(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def exact_visible_text_hash(parts: Iterable[str]) -> str:
    return sha256_text("\u241e".join(parts))


def business_normalize(value: str) -> str:
    """Remove only explicitly authorized presentation whitespace.

    Manual line breaks inside one paragraph are presentation whitespace, while
    paragraph boundaries, NBSP variants, punctuation, numbers and every other
    business character remain significant.
    """

    return _AUTHORIZED_WHITESPACE.sub("", value)


def business_content_hash(parts: Iterable[str]) -> str:
    # Empty paragraphs and presentation-only whitespace do not contribute to
    # business content; paragraph boundaries between non-empty items do.
    normalized = [item for value in parts if (item := business_normalize(value))]
    return sha256_text("\u241e".join(normalized))
