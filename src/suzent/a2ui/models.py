"""
A2UI component models for structured agent-to-UI rendering.

Agents describe UI surfaces as nested component trees using these Pydantic models.
The frontend's A2UIRenderer maps each type to its React component.

Component hierarchy:
  Leaf:       A2UIText, A2UIBadge, A2UIButton, A2UITable, A2UIForm,
              A2UIList, A2UIProgress, A2UIDivider, A2UIHtml
  Container:  A2UICard, A2UIColumns, A2UIStack  (hold children[])
  Top-level:  A2UISurface  (id + root component)
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Optional, Union

from pydantic import AliasChoices, BaseModel, Field, field_validator


# ── Leaf Components ────────────────────────────────────────────────────


class A2UIText(BaseModel):
    """Plain text block with typographic variants."""

    type: Literal["text"] = "text"
    content: str = Field(validation_alias=AliasChoices("content", "text"))
    variant: Literal["body", "heading", "subheading", "caption", "code"] = "body"
    markdown: bool = False


class A2UIBadge(BaseModel):
    """Inline colored label chip."""

    type: Literal["badge"] = "badge"
    label: str
    color: Literal["default", "success", "warning", "error", "info"] = "default"


class A2UIButton(BaseModel):
    """Clickable action button. Sends {action, context} back to agent."""

    type: Literal["button"] = "button"
    label: str
    action: str
    context: dict[str, Any] = Field(default_factory=dict)
    variant: Literal["primary", "secondary", "danger"] = "primary"
    disabled: bool = False


class A2UITableColumn(BaseModel):
    """Column definition for A2UITable."""

    key: str
    label: str
    width: Optional[str] = None


class A2UITable(BaseModel):
    """Data table with defined columns, row dicts, and optional client-side sort/search."""

    type: Literal["table"] = "table"
    columns: list[A2UITableColumn]
    rows: list[dict[str, Any]]
    sortable: bool = False
    searchable: bool = False


class A2UIFormField(BaseModel):
    """Single field within a form."""

    name: str
    label: str
    type: Literal[
        "text",
        "number",
        "select",
        "multiselect",
        "checkbox",
        "textarea",
    ] = "text"
    options: list[str] = Field(default_factory=list)  # for select fields
    allow_free_text: bool = False
    required: bool = False
    default: Any = None
    placeholder: str = ""


class A2UIForm(BaseModel):
    """Form with labeled fields. Sends {action, data} back to agent on submit."""

    type: Literal["form"] = "form"
    fields: list[A2UIFormField]
    submit_label: str = "Submit"
    action: str
    paged: bool = False


class A2UIList(BaseModel):
    """Ordered or unordered list of string items."""

    type: Literal["list"] = "list"
    items: list[str]
    ordered: bool = False


class A2UIProgress(BaseModel):
    """Progress bar, value 0–100."""

    type: Literal["progress"] = "progress"
    value: float
    label: Optional[str] = None


class A2UIDivider(BaseModel):
    """Horizontal rule separator."""

    type: Literal["divider"] = "divider"


class A2UIMetric(BaseModel):
    """Compact KPI / stat tile with optional trend delta and inline sparkline."""

    type: Literal["metric"] = "metric"
    label: str
    value: str
    delta: Optional[str] = None
    trend: Literal["up", "down", "neutral"] = "neutral"
    caption: Optional[str] = None
    sparkline: Optional[list[float]] = None

    @field_validator("value", mode="before")
    @classmethod
    def _coerce_value(cls, v: Any) -> Any:
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return f"{v:g}"
        return v


class A2UIChartSeries(BaseModel):
    """Single data series inside A2UIChart."""

    name: str
    values: list[float]
    color: Optional[
        Literal["accent", "info", "success", "warning", "error", "muted"]
    ] = None


class A2UIChart(BaseModel):
    """Declarative native chart (bar, line, area, donut) with client-side tooltips."""

    type: Literal["chart"] = "chart"
    chart_type: Literal["bar", "line", "area", "donut"] = "bar"
    title: Optional[str] = None
    labels: list[str]
    series: list[A2UIChartSeries]
    unit: Optional[str] = None
    height: Optional[int] = None


class A2UICallout(BaseModel):
    """Semantic notice, key insight, tip, or warning banner."""

    type: Literal["callout"] = "callout"
    title: Optional[str] = None
    content: str
    tone: Literal["info", "success", "warning", "error", "neutral"] = "info"
    markdown: bool = True


class A2UITimelineItem(BaseModel):
    """Single milestone or event entry inside A2UITimeline."""

    title: str
    time: Optional[str] = None
    description: Optional[str] = None
    status: Literal["done", "active", "pending", "error"] = "done"


class A2UITimeline(BaseModel):
    """Chronological timeline for roadmaps, itineraries, or incident logs."""

    type: Literal["timeline"] = "timeline"
    events: list[A2UITimelineItem]


class A2UIKeyValueItem(BaseModel):
    """Single labeled fact inside A2UIKeyValue."""

    label: str
    value: str
    hint: Optional[str] = None
    copyable: bool = False


class A2UIKeyValue(BaseModel):
    """Structured key-value spec grid or list with optional one-click copy."""

    type: Literal["kv"] = "kv"
    entries: list[A2UIKeyValueItem]
    layout: Literal["grid", "list"] = "grid"


class A2UIImage(BaseModel):
    """Visual image block with optional caption, subtitle, and aspect ratio."""

    type: Literal["image"] = "image"
    src: str
    alt: str = ""
    caption: Optional[str] = None
    subtitle: Optional[str] = None
    aspect: Literal["auto", "square", "video", "wide", "portrait"] = "auto"


class A2UIHtml(BaseModel):
    """Free-form HTML artifact rendered in a sandboxed iframe.

    Use this for rich, self-contained UI that the typed components can't express:
    charts, SVG diagrams, custom dashboards, interactive prototypes. The HTML runs
    in a sandboxed iframe (scripts allowed, isolated from the host app — no access
    to cookies, storage, or the parent DOM).

    To send feedback back to the agent, the HTML can post a message to the host:
        window.parent.postMessage(
            {"type": "a2ui:action", "action": "my_action", "context": {...}},
            "*",
        )
    This is delivered to the agent exactly like a button click or form submit.
    """

    type: Literal["html"] = "html"
    html: str
    # Optional fixed height in px. When omitted the iframe auto-sizes to its
    # content (the host injects a small resize reporter).
    height: Optional[int] = None


# ── Container Components ───────────────────────────────────────────────
# Forward references resolved via model_rebuild() after all classes are defined.


class A2UICard(BaseModel):
    """Titled card container with arbitrary children."""

    type: Literal["card"] = "card"
    title: Optional[str] = None
    children: list[A2UIComponent]  # type: ignore[name-defined]


class A2UIColumns(BaseModel):
    """Horizontal flex layout. ratios=[1,2] gives 1:2 column widths."""

    type: Literal["columns"] = "columns"
    children: list[A2UIComponent]  # type: ignore[name-defined]
    ratios: Optional[list[float]] = None


class A2UIStack(BaseModel):
    """Vertical flex stack with configurable gap."""

    type: Literal["stack"] = "stack"
    children: list[A2UIComponent]  # type: ignore[name-defined]
    gap: Literal["sm", "md", "lg"] = "md"


class A2UITabItem(BaseModel):
    """Single tab panel inside A2UITabs."""

    label: str
    id: Optional[str] = None
    children: list[A2UIComponent]  # type: ignore[name-defined]


class A2UITabs(BaseModel):
    """Client-side tabbed container. Switching tabs happens locally without LLM round-trips."""

    type: Literal["tabs"] = "tabs"
    tabs: list[A2UITabItem]
    default_tab: Optional[str] = None


class A2UICollapsible(BaseModel):
    """Expandable/collapsible section for progressive disclosure without LLM round-trips."""

    type: Literal["collapsible"] = "collapsible"
    title: str
    summary: Optional[str] = None
    default_open: bool = False
    children: list[A2UIComponent]  # type: ignore[name-defined]


# ── Union Type ─────────────────────────────────────────────────────────

A2UIComponent = Annotated[
    Union[
        A2UIText,
        A2UIBadge,
        A2UIButton,
        A2UITable,
        A2UIForm,
        A2UIList,
        A2UIProgress,
        A2UIDivider,
        A2UIMetric,
        A2UIChart,
        A2UICallout,
        A2UITimeline,
        A2UIKeyValue,
        A2UIImage,
        A2UIHtml,
        A2UICard,
        A2UIColumns,
        A2UIStack,
        A2UITabs,
        A2UICollapsible,
    ],
    Field(discriminator="type"),
]

# Resolve forward references in container models
A2UICard.model_rebuild()
A2UIColumns.model_rebuild()
A2UIStack.model_rebuild()
A2UITabItem.model_rebuild()
A2UITabs.model_rebuild()
A2UICollapsible.model_rebuild()


# ── Top-level Surface ──────────────────────────────────────────────────


class A2UISurface(BaseModel):
    """
    Top-level canvas surface.

    id:        Stable identifier. Calling render_ui with the same id replaces (upserts)
               the existing surface in the canvas.
    title:     Optional display title shown in the canvas tab strip.
    component: Root component — can be any A2UIComponent, typically a Card or Stack
               to group multiple sub-components.
    target:    "inline" (default) renders the surface inside the chat message.
               "canvas" renders it in the side panel, for surfaces kept in view
               and updated while the conversation continues.
    """

    id: str = Field(validation_alias=AliasChoices("id", "surface_id", "surfaceId"))
    title: Optional[str] = None
    component: A2UIComponent
    target: Literal["canvas", "inline"] = "inline"
