"""Freefall-style 3-tier UI grounding resolver over co-registered frame + ElementTable.

Resolution cascade (cheapest and most deterministic first):
0. Direct ``#N`` element index in ``ElementTable`` (0 ms).
1. In-memory Accessibility fuzzy + role + reading-order ordinal + localized UI
   synonym match (<2 ms, zero model cost).
2. Typed Decision-model choice over the reading-order numbered ``ElementTable``
   (``#N role "label" @cx,cy``, ~250 ms, text-only).
3. Dedicated 1-shot Vision grounding on the co-captured ``DesktopFrame.jpeg``
   (0..1000 grid projected through ``frame.region`` to physical pixels, ~400 ms).
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field, create_model

from suzent.core.decisions import Decided, decide
from suzent.desktop.elements import (
    DesktopFrame,
    ElementTable,
    TrackedElement,
    is_browser_app_name,
)
from suzent.logger import get_logger

logger = get_logger(__name__)

_TEXT_ROLES: frozenset[str] = frozenset(
    {"textfield", "textarea", "searchfield", "combobox"}
)
_BUTTON_ROLES: frozenset[str] = frozenset(
    {
        "button",
        "menubutton",
        "popupbutton",
        "checkbox",
        "radio",
        "tab",
        "menuitem",
        "switch",
    }
)
_PRIMARY_LABEL_ROLES: frozenset[str] = frozenset(
    {"statictext", "cell", "row", "treeitem"}
)

_ROLE_HINTS: dict[str, frozenset[str]] = {
    "button": _BUTTON_ROLES,
    "btn": _BUTTON_ROLES,
    "按钮": _BUTTON_ROLES,
    "图标": _BUTTON_ROLES | frozenset({"image"}),
    "icon": _BUTTON_ROLES | frozenset({"image"}),
    "field": _TEXT_ROLES,
    "input": _TEXT_ROLES,
    "box": _TEXT_ROLES,
    "textbox": _TEXT_ROLES,
    "searchbox": _TEXT_ROLES,
    "输入框": _TEXT_ROLES,
    "搜索框": _TEXT_ROLES,
    "文本框": _TEXT_ROLES,
    "tab": frozenset({"tab", "radio", "button"}),
    "标签": frozenset({"tab", "radio", "button"}),
    "标签页": frozenset({"tab", "radio", "button"}),
    "页签": frozenset({"tab", "radio", "button"}),
    "link": frozenset({"link"}),
    "链接": frozenset({"link"}),
    "menu": frozenset({"menuitem", "menubutton"}),
    "菜单": frozenset({"menuitem", "menubutton"}),
    "row": frozenset({"row", "cell", "statictext", "group"}),
    "song": frozenset({"group", "row", "statictext", "cell"}),
    "track": frozenset({"group", "row", "statictext", "cell"}),
    "歌曲": frozenset({"group", "row", "statictext", "cell"}),
    "歌名": frozenset({"group", "row", "statictext", "cell"}),
    "歌": frozenset({"group", "row", "statictext", "cell"}),
    "首": frozenset({"group", "row", "statictext", "cell"}),
    "曲": frozenset({"group", "row", "statictext", "cell"}),
    "行": frozenset({"group", "row", "cell"}),
    "项": frozenset({"group", "row", "cell", "statictext"}),
    "条": frozenset({"group", "row", "cell", "statictext"}),
}

_VISUAL_ONLY_TARGET_RE = re.compile(
    r"(?:进度条|滑块|波形|画布|拖动条|\d+\s*%|百分之\s*\d+|"
    r"\b(?:progress\s*bar|seek\s*bar|scrubber|waveform|canvas)\b)",
    re.IGNORECASE,
)
_BROWSER_CHROME_TARGET_RE = re.compile(
    r"(?:标签页|标签栏|页签|新建标签|关闭标签|地址栏|搜索栏|刷新|后退|前进|收藏夹|书签|扩展|插件|下载|历史记录|"
    r"最小化|最大化|还原|关闭窗口|"
    r"\b(?:tab|tabs|new\s*tab|close\s*tab|address\s*bar|url\s*bar|reload|refresh|back|forward|bookmark|extension|copilot)\b)",
    re.IGNORECASE,
)
_NUMBERED_TRACK_ROW_RE = re.compile(r"^\d{1,3}\s+\S")

_CN_DIGITS: dict[str, int] = {
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}

_CN_ORDINAL_RE = re.compile(
    r"第\s*([0-9]{1,2}|十[一二三四五六七八九]?|[一二两三四五六七八九])\s*(?:首歌|首曲|首音乐|个结果|条结果|首|曲|个|条|行|项)?"
)
_EN_ORDINAL_RE = re.compile(
    r"\b([0-9]{1,2})(?:st|nd|rd|th)\b|\b(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last)\b",
    re.IGNORECASE,
)
_EN_ORDINAL_WORDS: dict[str, int] = {
    "first": 1,
    "second": 2,
    "third": 3,
    "fourth": 4,
    "fifth": 5,
    "sixth": 6,
    "seventh": 7,
    "eighth": 8,
    "ninth": 9,
    "tenth": 10,
    "last": -1,
}


def _parse_cn_number(raw_num: str) -> int | None:
    s = raw_num.strip()
    if s.isdigit():
        return int(s)
    if s in _CN_DIGITS:
        return _CN_DIGITS[s]
    if s.startswith("十") and len(s) == 2 and s[1] in _CN_DIGITS:
        return 10 + _CN_DIGITS[s[1]]
    return None


_STOP_WORDS: frozenset[str] = frozenset(
    {
        "the",
        "a",
        "an",
        "on",
        "in",
        "of",
        "to",
        "at",
        "for",
        "please",
        "that",
        "this",
        "it",
        "item",
        "element",
        "named",
        "called",
        "labeled",
        "click",
        "double",
        "open",
        "press",
        "tap",
        "play",
        "的",
        "里",
        "里面",
        "中",
        "这个",
        "那个",
        "一下",
        "点击",
        "双击",
    }
)

# Bilingual UI control synonyms (e.g. Chinese speech vs English Electron aria-labels).
_LABEL_SYNONYMS: dict[str, tuple[str, ...]] = {
    "暂停": ("pause", "play", "暂停"),
    "暂停键": ("pause", "play", "暂停"),
    "播放": ("play", "播放全部", "播放"),
    "播放键": ("play", "pause", "播放"),
    "底部播放键": ("play", "pause"),
    "地址栏": ("地址和搜索栏", "address and search bar", "address bar"),
    "新建标签页": ("新建标签页", "new tab"),
    "刷新": ("刷新", "reload", "refresh"),
    "继续": ("play",),
    "下一首": ("next", "下一首", "下一曲"),
    "下一曲": ("next", "下一曲", "下一首"),
    "上一首": ("pre", "prev", "previous", "上一首", "上一曲"),
    "上一曲": ("pre", "prev", "previous", "上一曲", "上一首"),
    "搜索": ("search", "搜索", "查找"),
    "歌词": ("lyric", "lyrics", "词", "歌词"),
    "播放列表": ("playlist", "播放列表"),
    "音量": ("volume", "volume2", "mute", "音量"),
    "喜欢": ("like", "collect", "heart", "我喜欢的音乐", "喜欢"),
    "我喜欢": ("我喜欢的音乐", "like", "heart"),
    "我的音乐": ("我的", "我喜欢的音乐", "我的音乐"),
    "我的": ("我的", "我喜欢的音乐"),
    "后退": ("back", "backward", "后退", "返回"),
    "返回": ("back", "backward", "返回", "后退"),
    "关闭": ("close", "关闭"),
    "最小化": ("minimize", "最小化"),
    "最大化": ("maximize", "restore", "最大化", "还原"),
}


@dataclass(frozen=True)
class ResolvedTarget:
    """Grounded UI target ready for execution and safety evaluation."""

    phys_x: int
    phys_y: int
    label: str
    via: str  # "ref" | "ax" | "ax_choice" | "vision"
    elapsed_ms: float
    element: TrackedElement | None = None
    score: float = 1.0


class _ElementChoiceOutput(BaseModel):
    element_number: int = Field(
        description="Chosen #N element integer from the list, or 0 if none match."
    )


class _VisionGroundingOutput(BaseModel):
    found: bool = Field(description="True if the target is visible in the screenshot.")
    x: int = Field(
        default=0,
        ge=0,
        le=1000,
        description="Horizontal center on the 0..1000 grid (0=left, 1000=right).",
    )
    y: int = Field(
        default=0,
        ge=0,
        le=1000,
        description="Vertical center on the 0..1000 grid (0=top, 1000=bottom).",
    )


class _BatchVisionTargetItem(BaseModel):
    index: int = Field(
        ge=0,
        description="0-based index corresponding to the numbered target in the prompt.",
    )
    found: bool = Field(
        description="True if this specific target is currently visible on screen."
    )
    x: int = Field(
        default=0,
        ge=0,
        le=1000,
        description="Horizontal clickable point on the 0..1000 grid (0=left, 1000=right).",
    )
    y: int = Field(
        default=0,
        ge=0,
        le=1000,
        description="Vertical clickable point on the 0..1000 grid (0=top, 1000=bottom).",
    )


class _BatchVisionGroundingOutput(BaseModel):
    items: list[_BatchVisionTargetItem] = Field(default_factory=list)


VisionGrounderFn = Callable[[str, DesktopFrame], Awaitable[tuple[int, int] | None]]
BatchVisionGrounderFn = Callable[
    [list[str], DesktopFrame], Awaitable[list[tuple[int, int] | None]]
]
DecideFn = Callable[..., Awaitable[Decided[Any] | None]]

_WINDOW_CHROME_ONLY_LABELS: frozenset[str] = frozenset(
    {
        "",
        "close",
        "minimize",
        "minimise",
        "maximize",
        "maximise",
        "restore",
        "restoredown",
        "zoom",
        "fullscreen",
        "system",
        "application",
        "关闭",
        "最小化",
        "最大化",
        "还原",
        "向下还原",
        "系统",
    }
)


def _has_only_window_chrome_controls(table: ElementTable | None) -> bool:
    """Return True when ``table`` exposes no in-app content controls (only OS titlebar buttons).

    Windowed OpenGL/DirectX/SDL/Canvas apps (e.g. games) expose 0 in-app UIA controls plus
    3-5 Win32 non-client titlebar buttons (Minimize/Maximize/Close). Tier 1 ``resolve_fast``
    already matches those chrome labels in <1ms; escalating non-chrome targets to L2
    ``/decisions`` against titlebar-only controls always returns ``'none'`` after 1.5s+.
    """
    if table is None:
        return True
    enabled = [e for e in table.elements.values() if e.enabled]
    if not enabled:
        return True
    if len(enabled) > 6:
        return False
    for el in enabled:
        if el.in_web_content:
            return False
        norm_lbl = _norm_compact(el.label or el.value)
        if norm_lbl not in _WINDOW_CHROME_ONLY_LABELS:
            return False
    return True


def _norm_compact(text: str) -> str:
    return re.sub(
        r"[\s\-_.,:;!?'\"()（）【】\[\]《》「」『』、，。：；！？/\\|]+",
        "",
        (text or "").strip().lower(),
    )


def _tokenize(text: str) -> list[str]:
    """Split Latin words and CJK runs into comparable tokens."""
    low = (text or "").lower()
    tokens: list[str] = []
    for m in re.finditer(r"[a-z0-9\u00c0-\u024f]+|[\u4e00-\u9fff]+", low):
        tok = m.group(0)
        if (
            tok.isascii()
            and len(tok) > 3
            and tok.endswith("s")
            and not tok.endswith("ss")
        ):
            tok = tok[:-1]
        tokens.append(tok)
    return tokens


def _extract_query_features(
    target: str,
) -> tuple[str, list[str], frozenset[str] | None, int | None]:
    raw = (target or "").strip()
    ordinal: int | None = None

    roles: set[str] = set()
    fallback_item_roles: set[str] = set()
    if any(
        k in raw
        for k in ("最后一首歌", "最后一首", "最后一个", "最后一条", "最后一项", "最后")
    ):
        ordinal = -1
        if any(k in raw for k in ("首", "歌", "曲")):
            roles.update(_ROLE_HINTS["歌"])
        else:
            fallback_item_roles.update(_ROLE_HINTS["项"])
        raw = re.sub(r"最后(?:一首歌|一首|一个|一条|一项)?", " ", raw, count=1)
    else:
        m_cn = _CN_ORDINAL_RE.search(raw)
        if m_cn:
            parsed_n = _parse_cn_number(m_cn.group(1))
            if parsed_n is not None and parsed_n > 0:
                ordinal = parsed_n
                matched_ord = m_cn.group(0)
                if any(k in matched_ord for k in ("首", "歌", "曲")):
                    roles.update(_ROLE_HINTS["歌"])
                elif "行" in matched_ord:
                    roles.update(_ROLE_HINTS["行"])
                elif any(k in matched_ord for k in ("个", "条", "项")):
                    fallback_item_roles.update(_ROLE_HINTS["项"])
                raw = raw[: m_cn.start()] + " " + raw[m_cn.end() :]
        else:
            m_en = _EN_ORDINAL_RE.search(raw)
            if m_en:
                ordinal = (
                    int(m_en.group(1))
                    if m_en.group(1)
                    else _EN_ORDINAL_WORDS[m_en.group(2).lower()]
                )
                raw = raw[: m_en.start()] + " " + raw[m_en.end() :]

    cleaned_tokens: list[str] = []
    for tok in _tokenize(raw):
        if tok in _LABEL_SYNONYMS:
            # Keep known UI control names intact (e.g. "下一首", "上一首") instead of stripping "首".
            cleaned_tokens.append(tok)
            continue
        if tok in _ROLE_HINTS:
            roles.update(_ROLE_HINTS[tok])
            continue
        # Strip multi-char trailing Chinese role suffix like "暂停按钮" -> "暂停" + role=button
        stripped = tok
        if not tok.isascii():
            for hint_word, hint_roles in sorted(
                _ROLE_HINTS.items(), key=lambda kv: len(kv[0]), reverse=True
            ):
                if (
                    not hint_word.isascii()
                    and len(hint_word) >= 2
                    and len(tok) > len(hint_word)
                    and tok.endswith(hint_word)
                ):
                    roles.update(hint_roles)
                    stripped = tok[: -len(hint_word)]
                    break
        if stripped and stripped not in _STOP_WORDS:
            if stripped in _ROLE_HINTS and ordinal is not None:
                roles.update(_ROLE_HINTS[stripped])
            else:
                cleaned_tokens.append(stripped)

    final_roles = roles or fallback_item_roles
    content_phrase = " ".join(cleaned_tokens).strip()
    return (
        content_phrase,
        cleaned_tokens,
        frozenset(final_roles) if final_roles else None,
        ordinal,
    )


def _score_element(
    el: TrackedElement,
    *,
    content_phrase: str,
    content_tokens: list[str],
    desired_roles: frozenset[str] | None,
) -> float:
    if not el.enabled:
        return 0.0
    cand_text = f"{el.label} {el.value}".strip()
    if not cand_text and not desired_roles:
        return 0.0

    q_compact = _norm_compact(content_phrase)
    l_compact = _norm_compact(el.label)
    v_compact = _norm_compact(el.value)

    # Check direct & synonym exact/prefix matches first.
    expanded_queries = [q_compact] if q_compact else []
    for syn in _LABEL_SYNONYMS.get(content_phrase.strip(), ()):
        sc = _norm_compact(syn)
        if sc and sc not in expanded_queries:
            expanded_queries.append(sc)

    score = 0.0
    strong_prefix_or_lead = False
    cand_words = set(_tokenize(cand_text))
    for eq in expanded_queries:
        if not eq:
            continue
        if eq == l_compact or (v_compact and eq == v_compact):
            score = max(score, 0.98 if eq == q_compact else 0.94)
            strong_prefix_or_lead = True
        elif eq.isascii() and eq.isalpha():
            # Prevent ASCII word prefix false-positives like "play" matching "playlist":
            # require whole-word token match for short pure-ASCII synonyms!
            if eq in cand_words:
                score = max(score, 0.86 if len(l_compact) <= len(eq) + 20 else 0.72)
                strong_prefix_or_lead = True
        elif l_compact.startswith(eq):
            extra = len(l_compact) - len(eq)
            if len(eq) >= 4:
                # Multi-column song/file rows start directly with "01 Title (Subtitle)..."
                score = max(score, 0.90 if extra <= 60 else 0.84)
                strong_prefix_or_lead = True
            else:
                score = max(score, 0.86 if extra <= 55 else 0.66)
        elif len(eq) >= 2 and eq in l_compact:
            pos = l_compact.find(eq)
            extra = len(l_compact) - len(eq)
            if pos <= 8 and len(eq) >= 4:
                # e.g. "STORM II" inside "01stormii风暴partii..." (right after 2-digit track index)
                score = max(score, 0.85)
                strong_prefix_or_lead = True
            else:
                score = max(score, 0.78 if extra <= 55 else 0.58)
        elif len(eq) >= 5 and len(l_compact) >= 5:
            # Shared leading prefix fuzzy match (e.g. ASR "潜影科技robotcamara" vs
            # actual tab "潜影科技robotcameramanbp202612161pdf": 12/15 = 80% prefix match).
            common_pfx = 0
            for ca, cb in zip(eq, l_compact):
                if ca != cb:
                    break
                common_pfx += 1
            if common_pfx >= 4 and (common_pfx / len(eq)) >= 0.65:
                score = max(score, 0.82)
                strong_prefix_or_lead = True

    if score < 0.62 and content_tokens:
        cand_tokens = _tokenize(cand_text)
        cand_low = cand_text.lower()
        hits = 0.0
        for tok in content_tokens:
            if tok in cand_tokens or (not tok.isascii() and tok in cand_low):
                hits += 1.0
            elif any(
                ct.startswith(tok) or tok.startswith(ct)
                for ct in cand_tokens
                if len(ct) >= 3 and len(tok) >= 3
            ):
                hits += 0.8
        ratio = hits / len(content_tokens)
        token_score = ratio * 0.86
        # Also reward a tight short element whose entire text appears inside a long visual row query
        # (e.g. query="01 STORM II (风暴 Part II)", element label="风暴 Part II").
        if (
            l_compact
            and len(l_compact) >= 4
            and q_compact
            and l_compact in q_compact
            and el.role != "link"
        ):
            token_score = max(token_score, 0.78)
        score = max(score, token_score)
    elif score == 0.0 and not content_tokens and desired_roles:
        if el.role in desired_roles:
            score = 0.65
            # When the caller explicitly asked for a tab without label tokens (e.g. "second tab"),
            # prefer native `tab` controls over generic `button` fallbacks in the same window.
            if desired_roles == _ROLE_HINTS["tab"] and el.role == "tab":
                score += 0.20
        else:
            score = 0.0

    if score <= 0.0:
        return 0.0

    # Penalize bloated multi-column row concatenations only when query didn't match the leading title.
    if (
        not strong_prefix_or_lead
        and content_phrase
        and len(el.label) > max(len(content_phrase) * 3, len(content_phrase) + 80)
    ):
        score -= 0.14

    # Role suitability weighting.
    if desired_roles is not None:
        if el.role in desired_roles:
            score += 0.12
        else:
            score *= 0.68
    else:
        if el.role in _BUTTON_ROLES or el.role in _TEXT_ROLES:
            score += 0.06
        elif el.role in _PRIMARY_LABEL_ROLES:
            score += 0.04
        elif el.role == "link":
            # Secondary Artist/Album hyperlinks in Electron tables must not beat primary song/row titles.
            score -= 0.18
        elif el.role == "group":
            score -= 0.05

    return max(0.0, score)


def match_element_table(
    target: str, table: ElementTable, *, threshold: float = 0.62
) -> tuple[TrackedElement, float] | None:
    """Tier 1 (<2 ms) lexical, role, synonym, and reading-order ordinal matcher."""
    if _VISUAL_ONLY_TARGET_RE.search(target or ""):
        return None

    m_ref = re.fullmatch(r"@?#?(\d{1,4})", (target or "").strip())
    if m_ref:
        el = table.get(int(m_ref.group(1)))
        return (el, 1.0) if el is not None else None

    ordered = table.reading_order()
    if not ordered:
        return None

    content_phrase, content_tokens, desired_roles, ordinal = _extract_query_features(
        target
    )

    # Pure ordinal row/song request (e.g. "第二首歌", "第三首", "first song", "play the 2nd track"):
    # select directly from visible numbered/wide track rows in reading order only when no
    # conflicting control role (such as tab, button, input, or link) was requested.
    if (
        ordinal is not None
        and not content_tokens
        and (desired_roles is None or bool(desired_roles & {"group", "row"}))
    ):
        numbered_rows = [
            el
            for el in ordered
            if el.enabled
            and el.role in {"group", "row"}
            and el.phys_rect[2] >= 400.0
            and _NUMBERED_TRACK_ROW_RE.match(el.label)
        ]
        if numbered_rows:
            idx = len(numbered_rows) - 1 if ordinal == -1 else ordinal - 1
            if 0 <= idx < len(numbered_rows):
                return numbered_rows[idx], 0.94

    scored: list[tuple[float, TrackedElement]] = []
    for el in ordered:
        if _is_active_browser_tab_hijack(target, el, table):
            continue
        s = _score_element(
            el,
            content_phrase=content_phrase,
            content_tokens=content_tokens,
            desired_roles=desired_roles,
        )
        if s > 0.0:
            scored.append((s, el))

    if not scored:
        return None

    best_score = max(s for s, _ in scored)
    if best_score < threshold:
        return None

    if ordinal is None:
        # Prefer higher score, then tighter/exact label length (e.g. button "play" over
        # button "play 播放全部"), then top-to-bottom reading order.
        scored.sort(
            key=lambda pair: (
                round(pair[0], 4),
                -len(pair[1].label),
                -pair[1].phys_rect[1],
            ),
            reverse=True,
        )
        return scored[0][1], min(1.0, scored[0][0])

    near_best = [el for s, el in scored if s >= best_score - 0.15]
    if not near_best:
        return None
    idx = len(near_best) - 1 if ordinal == -1 else ordinal - 1
    if 0 <= idx < len(near_best):
        return near_best[idx], best_score
    return None


async def default_vision_grounder(
    target: str, frame: DesktopFrame
) -> tuple[int, int] | None:
    """Tier 3 1-shot GUI grounding on the co-captured frame using ``ModelRole.VISION``."""
    from pydantic_ai import Agent
    from pydantic_ai.messages import BinaryContent

    from suzent.core.model_factory import build_thinking_settings
    from suzent.core.role_router import ModelRole, get_role_router

    router = get_role_router()
    try:
        model = router.resolve(ModelRole.VISION)
        model_id = router.get_model_id(ModelRole.VISION) or ""
    except Exception as exc:
        logger.debug("Vision grounder unavailable: {!r}", exc)
        return None

    provider_id = (
        model_id.partition("/")[0].strip().lower() if "/" in model_id else None
    )
    settings = build_thinking_settings("low", provider_id=provider_id) or None

    browser_scope_note = ""
    if is_browser_app_name(frame.app_name) and not _BROWSER_CHROME_TARGET_RE.search(
        target
    ):
        browser_scope_note = (
            " The screenshot shows a web browser window: locate the target INSIDE the "
            "webpage content viewport, and ignore the browser's own outer chrome "
            "(top titlebar, address bar, browser toolbar icons such as Copilot/chat, "
            "and the browser tab strip)."
        )

    agent = Agent(
        model,
        output_type=_VisionGroundingOutput,
        instructions=(
            "You are a fast, precise GUI grounding model. Given a screenshot, locate a "
            "clickable point on the requested UI control or visual item on a 0..1000 normalized grid "
            "(x=0 left edge, x=1000 right edge; y=0 top edge, y=1000 bottom edge). "
            "For partially overlapped items (such as fanned playing cards, stacked tabs, or layered tiles), "
            "return a point inside the target's visible, uncovered region rather than an occluded center "
            "covered by a neighboring item. "
            "Set found=False if the target is not visible." + browser_scope_note
        ),
    )
    payload = [
        f"Locate clickable point for: {target}",
        BinaryContent(data=frame.jpeg, media_type="image/jpeg"),
    ]
    try:
        try:
            res = await asyncio.wait_for(
                agent.run(payload, model_settings=settings),
                timeout=12.0,
            )
        except Exception:
            if settings is None:
                raise
            res = await asyncio.wait_for(agent.run(payload), timeout=12.0)
    except Exception as exc:
        logger.warning("Vision grounding call failed ({})", type(exc).__name__)
        return None

    out = res.output
    if not out.found:
        return None
    return frame.region.norm1000_to_phys(out.x, out.y)


async def default_batch_vision_grounder(
    targets: list[str], frame: DesktopFrame
) -> list[tuple[int, int] | None]:
    """Locate multiple visual targets on a single screenshot in one ``ModelRole.VISION`` round-trip."""
    if not targets:
        return []
    if len(targets) == 1:
        return [await default_vision_grounder(targets[0], frame)]

    from pydantic_ai import Agent
    from pydantic_ai.messages import BinaryContent

    from suzent.core.model_factory import build_thinking_settings
    from suzent.core.role_router import ModelRole, get_role_router

    router = get_role_router()
    try:
        model = router.resolve(ModelRole.VISION)
        model_id = router.get_model_id(ModelRole.VISION) or ""
    except Exception as exc:
        logger.debug("Batch vision grounder unavailable: {!r}", exc)
        return [None] * len(targets)

    provider_id = (
        model_id.partition("/")[0].strip().lower() if "/" in model_id else None
    )
    settings = build_thinking_settings("low", provider_id=provider_id) or None

    browser_scope_note = ""
    if is_browser_app_name(frame.app_name) and not any(
        _BROWSER_CHROME_TARGET_RE.search(t) for t in targets
    ):
        browser_scope_note = (
            " The screenshot shows a web browser window: locate targets INSIDE the "
            "webpage content viewport, ignoring outer browser chrome and tabs."
        )

    numbered_lines = "\n".join(f"{idx}: {t}" for idx, t in enumerate(targets))
    agent = Agent(
        model,
        output_type=_BatchVisionGroundingOutput,
        instructions=(
            "You are a fast, precise multi-target GUI grounding model. Given one screenshot and "
            "a numbered list of targets (0..N-1), return one item per index on the 0..1000 normalized grid "
            "(x=0 left edge, x=1000 right edge; y=0 top edge, y=1000 bottom edge). "
            "1) When multiple targets refer to distinct items of the same kind or rank (e.g. two Aces, "
            "multiple cards, or ordinal items), assign each target index to a DISTINCT visible instance "
            "left-to-right or top-to-bottom—never assign the exact same instance twice unless asked to click "
            "the same button again. "
            "2) For partially overlapped items (such as fanned playing cards or stacked tabs), return a point "
            "inside each target's visible, uncovered region rather than an occluded center. "
            "3) Set found=False for any target not currently visible on this screen."
            + browser_scope_note
        ),
    )
    payload = [
        f"Locate clickable points for each numbered target:\n{numbered_lines}",
        BinaryContent(data=frame.jpeg, media_type="image/jpeg"),
    ]
    try:
        try:
            res = await asyncio.wait_for(
                agent.run(payload, model_settings=settings),
                timeout=14.0,
            )
        except Exception:
            if settings is None:
                raise
            res = await asyncio.wait_for(agent.run(payload), timeout=14.0)
    except Exception as exc:
        logger.warning("Batch vision grounding call failed ({})", type(exc).__name__)
        return [None] * len(targets)

    results: list[tuple[int, int] | None] = [None] * len(targets)
    for item in res.output.items:
        if 0 <= item.index < len(targets) and item.found:
            results[item.index] = frame.region.norm1000_to_phys(item.x, item.y)
    return results


_CHOICE_INSTRUCTIONS = """You match a user's spoken or written UI target description to one numbered \
accessibility element from the current window on screen (listed in top-to-bottom reading order, \
with @x,y showing its 0..1000 position on the screen).
Targets frequently come from live speech recognition (ASR) and may contain Chinese homophones or \
phonetic near-matches (e.g. '前沿科技' spoken for '潜影科技', or slight English spelling differences). \
In a web browser window, elements tagged [browser-tab] or [browser-chrome] belong to the browser's \
outer tab strip or toolbar, NOT the webpage content. Never pick a [browser-tab] or [browser-chrome] \
element when the user is looking for a button, card, input, or item inside the webpage itself \
(return 'none' so vision grounding can click it on the webpage). \
Select the matching element ID string (without #) when an element is a clear semantic, translated, \
or phonetic match; return 'none' if none of the listed elements plausibly correspond."""


def _is_active_browser_tab_hijack(
    target: str, chosen: TrackedElement, table: ElementTable
) -> bool:
    """Detect when L2 mistakenly picks the already-active browser tab for an in-page click
    (e.g. target='空白文档' matching active tab 'Google 文档')."""
    if not is_browser_app_name(table.app_name):
        return False
    if chosen.in_web_content or chosen.role != "tab":
        return False
    if _BROWSER_CHROME_TARGET_RE.search(target):
        return False
    tab_label = (chosen.label or "").strip().lower()
    win_title = (table.window_title or "").strip().lower()
    if not tab_label or not win_title:
        return False
    prefix_probe = tab_label[: min(len(tab_label), 18)]
    if not win_title.startswith(prefix_probe):
        return False
    target_compact = re.sub(r"\s+", "", target.lower())
    tab_compact = re.sub(r"\s+", "", tab_label)
    return target_compact != tab_compact


class DesktopResolver:
    """Freefall-style 3-tier UI target resolver (L0 #N -> L1 AX -> L2 Decide || L3 Vision)."""

    def __init__(
        self,
        *,
        decide_fn: DecideFn = decide,
        vision_grounder: VisionGrounderFn | None = default_vision_grounder,
        batch_vision_grounder: BatchVisionGrounderFn | None = None,
        max_choices: int = 120,
        vision_hedge_delay_s: float = 0.20,
    ) -> None:
        self._decide_fn = decide_fn
        self._vision_grounder = vision_grounder
        self._batch_vision_grounder = batch_vision_grounder or (
            default_batch_vision_grounder
            if vision_grounder is default_vision_grounder
            else None
        )
        self._max_choices = max_choices
        self._vision_hedge_delay_s = vision_hedge_delay_s

    def can_decide_table(self, table: ElementTable | None) -> bool:
        """Return True when ``table`` has non-chrome content controls worth querying via L2 ``decide``."""
        return (
            table is not None
            and len(table) > 0
            and not _has_only_window_chrome_controls(table)
        )

    async def resolve_batch_vision(
        self,
        targets: list[str],
        *,
        frame: DesktopFrame | None,
    ) -> list[ResolvedTarget | None]:
        """Ground multiple visual targets against ``frame`` in a single round-trip."""
        if not targets or frame is None or self._vision_grounder is None:
            return [None] * len(targets)
        t0 = time.perf_counter()
        cleaned = [(t or "").strip() for t in targets]
        if self._batch_vision_grounder is not None:
            coords_list = await self._batch_vision_grounder(cleaned, frame)
        else:
            coords_list = list(
                await asyncio.gather(
                    *(self._vision_grounder(t, frame) for t in cleaned)
                )
            )
        elapsed = (time.perf_counter() - t0) * 1000.0
        out: list[ResolvedTarget | None] = []
        for raw, pt in zip(cleaned, coords_list, strict=False):
            if pt is None or not raw:
                out.append(None)
            else:
                out.append(
                    ResolvedTarget(
                        phys_x=pt[0],
                        phys_y=pt[1],
                        label=raw,
                        via="vision",
                        elapsed_ms=elapsed,
                        element=None,
                        score=0.78,
                    )
                )
        while len(out) < len(targets):
            out.append(None)
        return out

    def resolve_fast(
        self,
        target: str,
        *,
        table: ElementTable | None,
    ) -> ResolvedTarget | None:
        """Tier 0 (#N) + Tier 1 (in-memory AX match, <2 ms) without any LLM call."""
        t0 = time.perf_counter()
        raw = (target or "").strip()
        if not raw or table is None:
            return None

        m_num = re.fullmatch(r"@?#(\d{1,4})", raw)
        if m_num:
            el = table.get(int(m_num.group(1)))
            if el is not None:
                px, py = el.click_phys_point()
                return ResolvedTarget(
                    phys_x=px,
                    phys_y=py,
                    label=el.describe(),
                    via="ref",
                    elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                    element=el,
                    score=1.0,
                )
            return None

        if len(table) > 0:
            matched = match_element_table(raw, table)
            if matched is not None:
                el, score = matched
                px, py = el.click_phys_point()
                return ResolvedTarget(
                    phys_x=px,
                    phys_y=py,
                    label=el.describe(),
                    via="ax",
                    elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                    element=el,
                    score=score,
                )
        return None

    async def resolve(
        self,
        target: str,
        *,
        table: ElementTable | None,
        frame: DesktopFrame | None,
    ) -> ResolvedTarget | None:
        t0 = time.perf_counter()
        raw = (target or "").strip()
        if not raw:
            return None

        fast = self.resolve_fast(raw, table=table)
        if fast is not None:
            return fast

        # Explicit #N that wasn't in table must not hallucinate via vision.
        if re.fullmatch(r"@?#(\d{1,4})", raw):
            return None

        can_decide = self.can_decide_table(table) and not _VISUAL_ONLY_TARGET_RE.search(
            raw
        )
        can_vision = frame is not None and self._vision_grounder is not None

        # Speculative hedged race when both Tier 2 (text decision) and Tier 3 (vision)
        # are eligible: start Vision in parallel after a brief hedge delay (or immediately
        # when Tier 2 returns 'none'), canceling Vision if Tier 2 finds a match first.
        if can_decide and can_vision:
            assert (
                table is not None
                and frame is not None
                and self._vision_grounder is not None
            )
            start_vision_now = asyncio.Event()

            async def _hedged_vision() -> tuple[int, int] | None:
                if self._vision_hedge_delay_s > 0:
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(
                            start_vision_now.wait(),
                            timeout=self._vision_hedge_delay_s,
                        )
                return await self._vision_grounder(raw, frame)

            decision_task = asyncio.create_task(self._choose_via_decision(raw, table))
            vision_task = asyncio.create_task(_hedged_vision())
            try:
                try:
                    chosen = await decision_task
                except BaseException:
                    vision_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await vision_task
                    raise

                if chosen is not None:
                    vision_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await vision_task
                    px, py = chosen.click_phys_point()
                    return ResolvedTarget(
                        phys_x=px,
                        phys_y=py,
                        label=chosen.describe(),
                        via="ax_choice",
                        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                        element=chosen,
                        score=0.82,
                    )

                start_vision_now.set()
                pt = await vision_task
                if pt is not None:
                    px, py = pt
                    return ResolvedTarget(
                        phys_x=px,
                        phys_y=py,
                        label=raw,
                        via="vision",
                        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                        element=None,
                        score=0.78,
                    )
                return None
            finally:
                for child in (decision_task, vision_task):
                    if not child.done():
                        child.cancel()
                pending = [t for t in (decision_task, vision_task) if not t.done()]
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)

        # Tier 2 alone (no screenshot frame available)
        if can_decide and table is not None:
            chosen = await self._choose_via_decision(raw, table)
            if chosen is not None:
                px, py = chosen.click_phys_point()
                return ResolvedTarget(
                    phys_x=px,
                    phys_y=py,
                    label=chosen.describe(),
                    via="ax_choice",
                    elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                    element=chosen,
                    score=0.82,
                )

        # Tier 3 alone (e.g. visual-only slider/progress target or empty AX table)
        # IMPORTANT: Do NOT set element=snapped here! Custom canvas/seekbar points
        # (e.g. 31% along a progress bar) lie inside a parent container whose center
        # is completely different from Vision's exact (px, py).
        if can_vision and frame is not None and self._vision_grounder is not None:
            pt = await self._vision_grounder(raw, frame)
            if pt is not None:
                px, py = pt
                return ResolvedTarget(
                    phys_x=px,
                    phys_y=py,
                    label=raw,
                    via="vision",
                    elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                    element=None,
                    score=0.78,
                )

        return None

    async def _choose_via_decision(
        self, target: str, table: ElementTable
    ) -> TrackedElement | None:
        all_enabled = [e for e in table.reading_order() if e.enabled]
        if not all_enabled:
            return None
        is_browser = is_browser_app_name(table.app_name)
        wants_chrome = bool(_BROWSER_CHROME_TARGET_RE.search(target))
        if is_browser and not wants_chrome and len(all_enabled) > self._max_choices:
            # Keep webpage controls ahead of trailing browser vertical-tab clutter when truncating.
            web_els = [e for e in all_enabled if e.in_web_content]
            chrome_els = [e for e in all_enabled if not e.in_web_content]
            keep_ids = {e.num for e in (web_els + chrome_els)[: self._max_choices]}
            ordered = [e for e in all_enabled if e.num in keep_ids]
        else:
            ordered = all_enabled[: self._max_choices]

        lines: list[str] = []
        for el in ordered:
            ln = el.format_line()
            if is_browser and not el.in_web_content:
                tag = "[browser-tab]" if el.role == "tab" else "[browser-chrome]"
                ln = f"{ln} {tag}"
            lines.append(ln)

        prompt = (
            f"Window: {table.app_name} ({table.window_title})\n"
            f"Requested target: {target}\n"
            "Visible controls (top-to-bottom):\n" + "\n".join(lines)
        )
        # gemini-decision-1 requires a finite Literal/Enum rather than an unbounded int.
        choices_tuple = tuple(["none", *(str(el.num) for el in ordered)])
        ChoiceLiteral = Literal[choices_tuple]  # type: ignore[valid-type]
        DynamicChoiceModel = create_model(
            "_DynamicElementChoice",
            choice=(
                ChoiceLiteral,
                Field(
                    description="Element number string (without #) from the list, or 'none'."
                ),
            ),
        )
        decided = await self._decide_fn(
            DynamicChoiceModel,
            prompt,
            instructions=_CHOICE_INSTRUCTIONS,
        )
        if decided is None:
            return None
        raw_choice = getattr(decided.output, "choice", None)
        if raw_choice is None:
            # Backward-compatible fallback for custom test stubs returning element_number
            num_fallback = getattr(decided.output, "element_number", 0)
            chosen_fb = table.get(int(num_fallback)) if int(num_fallback) > 0 else None
            if chosen_fb is not None and _is_active_browser_tab_hijack(
                target, chosen_fb, table
            ):
                return None
            return chosen_fb
        choice_str = str(raw_choice).strip().lstrip("#")
        if not choice_str.isdigit() or choice_str == "0":
            return None
        if decided.confidence and decided.confidence_of("choice") < 0.55:
            return None
        chosen = table.get(int(choice_str))
        if chosen is not None and _is_active_browser_tab_hijack(target, chosen, table):
            logger.debug(
                "Rejected active browser tab hijack -> #{} (role={})",
                chosen.num,
                chosen.role,
            )
            return None
        return chosen
