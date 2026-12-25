import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ChatOutlineEntry, Message } from '../../types/api';
import {
  buildOrderByMessageIndex,
  isAtScrollEnd,
  type MarkerAnchor,
  orderForMessageIndex,
  positionFromAnchors,
  probeOffsetPx,
} from './chatMinimapPosition';
import {
  buildMarkers,
  buildOutlineMarkers,
  type ChatMinimapMarker,
  type ChatMinimapMessageTone,
  type MinimapLabels,
} from './chatMinimapMarkers';
import { MarkdownRenderer } from './MarkdownRenderer';
import { useI18n } from '../../i18n';
import { InformationPopover } from '../InformationPopover';

const MIN_MARKERS_TO_SHOW = 4;
// Ticks always sit this far apart, whatever the conversation's length. A long
// chat used to squeeze every tick into MAX_RAIL_PX until they merged into one
// solid smear that could be neither read nor aimed at; past that height the
// track slides under the rail instead of compressing, so a tick stays a tick.
const TICK_INTERVAL_PX = 11;
const MAX_RAIL_PX = 272;
// Breathing room at both ends of the track: ticks are drawn centered on their
// offset, so the first and last would otherwise be clipped by the viewport.
const TRACK_PADDING_PX = 4;
// How far the hover wave reaches, in track pixels.
const HOVER_WAVE_PX = 30;

interface ChatMinimapProps {
  messages: Message[];
  scrollContainerRef: React.RefObject<HTMLDivElement | null>;
  onJumpToMessage: (index: number) => void;
  /** Turns older than the loaded page, drawn ahead of the loaded ones. */
  outline?: ChatOutlineEntry[];
  onJumpToOutline?: (rawIndex: number) => void;
}

const markerToneClass: Record<ChatMinimapMessageTone, string> = {
  user: 'chat-minimap-marker-user',
  assistant: 'chat-minimap-marker-assistant',
  notice: 'chat-minimap-marker-notice',
  activity: 'chat-minimap-marker-activity',
};

const ChatMinimapComponent: React.FC<ChatMinimapProps> = ({
  messages,
  scrollContainerRef,
  onJumpToMessage,
  outline,
  onJumpToOutline,
}) => {
  const { t } = useI18n();
  const trackRef = useRef<HTMLDivElement | null>(null);
  const viewportRef = useRef<HTMLDivElement | null>(null);
  // Set while the wheel is driving the rail, so the follow-the-reader effect
  // does not fight the hand and the glide transition does not lag it.
  const [wheeling, setWheeling] = useState(false);
  const wheelIdleRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [scrollCenterRatio, setScrollCenterRatio] = useState(0.5);
  const [railOffsetPx, setRailOffsetPx] = useState(0);
  const [hoveredMarkerId, setHoveredMarkerId] = useState<string | null>(null);
  const [hoverPx, setHoverPx] = useState<number | null>(null);

  const labels = useMemo<MinimapLabels>(
    () => ({
      user: t('chatWindow.minimapPreview.user'),
      assistant: t('chatWindow.minimapPreview.assistant'),
      notice: t('chatWindow.minimapPreview.notice'),
      activity: t('chatWindow.minimapPreview.activity'),
      yes: t('chatMessage.canvasAction.yes'),
      no: t('chatMessage.canvasAction.no'),
      files: (count) => t('chatWindow.minimapPreview.files', { count }),
      images: (count) => t('chatWindow.minimapPreview.images', { count }),
      triggerKind: (kind) => t(`chatMessage.trigger.kind.${kind}`),
      triggerGoal: t('chatMessage.trigger.goal'),
      triggerRestart: t('chatMessage.trigger.restart'),
      triggerOther: t('chatMessage.trigger.other'),
    }),
    [t]
  );

  const loadedMarkers = useMemo(() => buildMarkers(messages, labels), [messages, labels]);
  const outlineMarkers = useMemo(
    () => (outline && outline.length > 0 ? buildOutlineMarkers(outline, labels) : []),
    [outline, labels]
  );
  const markers = useMemo(
    () => (outlineMarkers.length > 0 ? [...outlineMarkers, ...loadedMarkers] : loadedMarkers),
    [outlineMarkers, loadedMarkers]
  );

  // The track holds every tick at full spacing; the viewport shows as much of
  // it as fits and scrolls for the rest.
  const trackHeightPx =
    markers.length < 2 ? 0 : (markers.length - 1) * TICK_INTERVAL_PX + TRACK_PADDING_PX * 2;
  const viewportHeightPx = Math.min(MAX_RAIL_PX, trackHeightPx);
  const isScrollable = trackHeightPx > viewportHeightPx;

  const getMarkerTopPx = useCallback(
    (marker: ChatMinimapMarker): number => {
      const order = markers.indexOf(marker);
      if (order < 0) return TRACK_PADDING_PX;
      return TRACK_PADDING_PX + order * TICK_INTERVAL_PX;
    },
    [markers]
  );

  const getNearestMarkerAtPx = useCallback(
    (px: number): ChatMinimapMarker | null => {
      if (markers.length === 0) return null;
      return markers.reduce((nearest, marker) => {
        const nearestDistance = Math.abs(getMarkerTopPx(nearest) - px);
        const markerDistance = Math.abs(getMarkerTopPx(marker) - px);
        return markerDistance < nearestDistance ? marker : nearest;
      }, markers[0]);
    },
    [getMarkerTopPx, markers]
  );

  const hoveredMarker =
    hoveredMarkerId == null
      ? null
      : (markers.find((marker) => marker.id === hoveredMarkerId) ?? null);
  // The preview sits outside the clipped viewport, so it is placed in viewport
  // coordinates: the tick's offset in the track less how far the track has
  // been slid up.
  const previewTop = hoveredMarker
    ? getMarkerTopPx(hoveredMarker) - railOffsetPx
    : viewportHeightPx / 2;
  // Counted on the same ordinal axis as the ticks, so the total covers the
  // whole chat, unloaded outline included.
  const hoveredOrder = hoveredMarker ? markers.indexOf(hoveredMarker) + 1 : 0;
  const scrollCenterPx =
    TRACK_PADDING_PX + scrollCenterRatio * Math.max(0, trackHeightPx - TRACK_PADDING_PX * 2);

  const orderByMessageIndex = useMemo(() => buildOrderByMessageIndex(markers), [markers]);

  const updateMetrics = useCallback(() => {
    const el = scrollContainerRef.current;
    if (!el || markers.length < 2 || el.scrollHeight <= el.clientHeight) {
      setScrollCenterRatio(0.5);
      return;
    }

    // Sitting at the end means the last turn is what is being read, even
    // though a short final message never reaches the middle of the viewport.
    if (isAtScrollEnd(el.scrollTop, el.clientHeight, el.scrollHeight)) {
      setScrollCenterRatio(1);
      return;
    }

    // Read the position off the DOM rather than off scrollTop.
    //
    // The ticks are laid out one per marker at a fixed spacing -- an ordinal
    // axis -- while scrollTop measures pixels. Those agree only if every
    // message is the same height, and they are not: a turn can be one line or
    // a thousand. Worse, the rail draws a tick for every message in the chat
    // while the scroller only holds the ones currently loaded, so a pixel
    // ratio over 30 mounted messages was being read against a track covering
    // 76 -- at the top of the scroller the marker sat near the first tick
    // while the reader was three quarters of the way through the history.
    //
    // Asking which message is actually at the middle of the viewport settles
    // both: it is the same axis the ticks use, and a message that is not
    // mounted cannot be the answer.
    const centerY =
      el.getBoundingClientRect().top +
      probeOffsetPx(el.scrollTop, el.clientHeight, el.scrollHeight);
    const rows = el.querySelectorAll<HTMLElement>('[data-message-index]');

    // One anchor per turn, at the top of its first row -- not one per row.
    const anchors: MarkerAnchor[] = [];
    for (const row of Array.from(rows)) {
      const order = orderForMessageIndex(orderByMessageIndex, Number(row.dataset.messageIndex));
      if (order === null) continue;
      const previous = anchors[anchors.length - 1];
      if (previous && previous.order === order) continue;
      anchors.push({ order, top: row.getBoundingClientRect().top });
    }

    const position = positionFromAnchors(anchors, centerY);
    if (position === null) {
      setScrollCenterRatio(0.5);
      return;
    }

    setScrollCenterRatio(Math.max(0, Math.min(1, position / (markers.length - 1))));
  }, [scrollContainerRef, markers.length, orderByMessageIndex]);

  useEffect(() => {
    updateMetrics();
    const el = scrollContainerRef.current;
    if (!el) return;

    // Scroll fires far faster than the screen refreshes, and each event here
    // would otherwise re-render the whole rail. Coalesce to one update per
    // frame so dragging the scrollbar stays smooth while a turn streams.
    let frame: number | null = null;
    const scheduleUpdate = () => {
      if (frame !== null) return;
      frame = requestAnimationFrame(() => {
        frame = null;
        updateMetrics();
      });
    };

    el.addEventListener('scroll', scheduleUpdate, { passive: true });
    const resizeObserver = new ResizeObserver(scheduleUpdate);
    resizeObserver.observe(el);
    if (el.firstElementChild) resizeObserver.observe(el.firstElementChild);

    return () => {
      if (frame !== null) cancelAnimationFrame(frame);
      el.removeEventListener('scroll', scheduleUpdate);
      resizeObserver.disconnect();
    };
  }, [markers.length, scrollContainerRef, updateMetrics]);

  // Keep the stretch of conversation being read inside the rail's window. The
  // track is *slid* rather than scrolled: no scrollbar to put next to a rail
  // this thin, and the move is a transition, so a long chat's ticks glide into
  // place with the same motion the rail has when it fits on screen.
  // Suspended while the pointer is over the rail: pulling ticks out from under
  // the cursor mid-aim would make the rail impossible to use.
  // The rail is slid, never scrolled, so there is no scrollbar to reach for --
  // which also meant the ticks outside the window were unreachable while the
  // pointer was over the rail, because following the reader is suspended there
  // to stop ticks moving out from under the cursor. The wheel drives the slide
  // directly instead, so the whole conversation can be walked without the rail
  // ever growing a scrollbar.
  useEffect(() => {
    const viewport = viewportRef.current;
    if (!viewport || !isScrollable) return;

    const maxOffset = Math.max(0, trackHeightPx - viewportHeightPx);
    const onWheel = (event: WheelEvent) => {
      // The chat behind must not scroll with it.
      event.preventDefault();
      setWheeling(true);
      setRailOffsetPx((prev) => Math.max(0, Math.min(maxOffset, prev + event.deltaY)));
      if (wheelIdleRef.current) clearTimeout(wheelIdleRef.current);
      // Hand back to the follow-the-reader effect once the wheel settles.
      wheelIdleRef.current = setTimeout(() => setWheeling(false), 1200);
    };

    viewport.addEventListener('wheel', onWheel, { passive: false });
    return () => {
      viewport.removeEventListener('wheel', onWheel);
      if (wheelIdleRef.current) clearTimeout(wheelIdleRef.current);
    };
  }, [isScrollable, trackHeightPx, viewportHeightPx]);

  useEffect(() => {
    if (!isScrollable) {
      setRailOffsetPx(0);
      return;
    }
    if (hoverPx !== null || wheeling) return;
    const target = Math.max(
      0,
      Math.min(trackHeightPx - viewportHeightPx, scrollCenterPx - viewportHeightPx / 2)
    );
    setRailOffsetPx((previous) => (Math.abs(previous - target) < 1 ? previous : target));
  }, [hoverPx, wheeling, isScrollable, scrollCenterPx, trackHeightPx, viewportHeightPx]);

  const jumpToMarker = useCallback(
    (marker: ChatMinimapMarker) => {
      if (marker.rawIndex != null) onJumpToOutline?.(marker.rawIndex);
      else onJumpToMessage(marker.targetIndex);
    },
    [onJumpToMessage, onJumpToOutline]
  );

  // A tick is a 2px line, so most clicks land on the rail beside it. Those
  // used to scroll by pixel ratio, which named a different place than the
  // card on show -- and a different one on every click as rows rendered at
  // their real height. The rail now jumps to the tick the card is showing.
  const jumpFromRailPointer = useCallback(
    (event: React.PointerEvent<HTMLDivElement>) => {
      const track = trackRef.current;
      if (!track || event.button !== 0) return;
      const rect = track.getBoundingClientRect();
      const px = Math.max(0, Math.min(rect.height, event.clientY - rect.top));
      const marker = getNearestMarkerAtPx(px);
      if (marker) jumpToMarker(marker);
    },
    [getNearestMarkerAtPx, jumpToMarker]
  );

  const updateHoverFromPointer = useCallback(
    (event: React.PointerEvent<HTMLDivElement>) => {
      const track = trackRef.current;
      if (!track) return;

      const rect = track.getBoundingClientRect();
      const px = Math.max(0, Math.min(rect.height, event.clientY - rect.top));
      setHoverPx(px);
      setHoveredMarkerId(getNearestMarkerAtPx(px)?.id ?? null);
    },
    [getNearestMarkerAtPx]
  );

  const clearHover = useCallback(() => {
    setHoveredMarkerId(null);
    setHoverPx(null);
  }, []);

  // Below this, the conversation fits on screen and a near-empty rail
  // just looks sparse — skip the minimap entirely until it earns its place.
  if (markers.length < MIN_MARKERS_TO_SHOW) {
    return null;
  }

  return (
    <div
      className="chat-minimap absolute right-3 top-1/2 z-20 hidden -translate-y-1/2 md:block pointer-events-none"
      aria-label={t('chatWindow.minimapLabel')}
      onMouseLeave={clearHover}
    >
      <div className="chat-minimap-rail" style={{ height: `${viewportHeightPx}px` }}>
        {hoveredMarker && (
          <InformationPopover
            className="chat-minimap-preview pointer-events-none"
            style={{
              top: `${previewTop}px`,
            }}
          >
            <div className="min-w-0">
              {hoveredMarker.kind && (
                <div className="mb-0.5 truncate text-[10px] font-bold uppercase text-neutral-400 dark:text-neutral-500">
                  {hoveredMarker.kind}
                </div>
              )}
              <div className="flex min-w-0 items-baseline gap-3">
                <div className="min-w-0 flex-1 truncate text-[13px] font-semibold leading-snug text-neutral-900 dark:text-neutral-50">
                  {hoveredMarker.title}
                </div>
                <span
                  className="shrink-0 text-[10px] font-bold tabular-nums text-neutral-400 dark:text-neutral-500"
                  aria-label={t('chatWindow.minimapPosition', {
                    current: hoveredOrder,
                    total: markers.length,
                  })}
                >
                  {hoveredOrder}/{markers.length}
                </span>
              </div>
              {hoveredMarker.snippet && (
                <div className="chat-minimap-preview-body mt-1 text-[12px] leading-relaxed text-neutral-500 dark:text-neutral-300">
                  <MarkdownRenderer content={hoveredMarker.snippet} compact />
                </div>
              )}
              {hoveredMarker.meta.length > 0 && (
                <div className="mt-2 flex min-w-0 items-center gap-2 text-[10px] font-bold uppercase text-neutral-400 dark:text-neutral-500">
                  {hoveredMarker.meta.map((item) => (
                    <span key={item} className="truncate">
                      {item}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </InformationPopover>
        )}

        <div
          ref={viewportRef}
          className={[
            'chat-minimap-viewport pointer-events-auto',
            isScrollable ? 'chat-minimap-viewport-clipped' : '',
            // Fade only the edge that actually has track beyond it, so the
            // first and last ticks are not dissolved by the very gradient
            // meant to say "there is more".
            isScrollable && railOffsetPx > 0.5 ? 'chat-minimap-viewport-fade-top' : '',
            isScrollable && railOffsetPx < trackHeightPx - viewportHeightPx - 0.5
              ? 'chat-minimap-viewport-fade-bottom'
              : '',
          ]
            .filter(Boolean)
            .join(' ')}
          onPointerDown={jumpFromRailPointer}
          onPointerMove={updateHoverFromPointer}
          onPointerEnter={updateHoverFromPointer}
          title={t('chatWindow.minimapLabel')}
        >
          <div
            ref={trackRef}
            className={`chat-minimap-track${wheeling ? ' chat-minimap-track-dragging' : ''}`}
            style={{
              height: `${trackHeightPx}px`,
              transform: `translateY(${-railOffsetPx}px)`,
            }}
          >
            {markers.map((marker) => {
              const top = getMarkerTopPx(marker);
              const hoverDistance = hoverPx == null ? null : Math.abs(top - hoverPx);
              const influence =
                hoverDistance == null ? 0 : Math.max(0, 1 - hoverDistance / HOVER_WAVE_PX);
              const isHovered = hoveredMarker?.id === marker.id;
              const isNearScrollCenter =
                hoverPx == null && Math.abs(top - scrollCenterPx) < TICK_INTERVAL_PX / 2;
              return (
                <button
                  key={marker.id}
                  type="button"
                  className={`chat-minimap-marker ${markerToneClass[marker.tone]}${isHovered ? ' chat-minimap-marker-hovered' : ''}${isNearScrollCenter ? ' chat-minimap-marker-current' : ''}`}
                  style={{
                    top: `${top}px`,
                    ['--minimap-wave' as string]: influence.toFixed(3),
                  }}
                  onPointerDown={(event) => event.stopPropagation()}
                  onMouseEnter={() => {
                    setHoveredMarkerId(marker.id);
                    setHoverPx(top);
                  }}
                  onFocus={() => {
                    setHoveredMarkerId(marker.id);
                    setHoverPx(top);
                  }}
                  onBlur={clearHover}
                  onClick={(event) => {
                    event.stopPropagation();
                    jumpToMarker(marker);
                  }}
                  title={t('chatWindow.jumpToMessage', { count: marker.number })}
                  aria-label={t('chatWindow.jumpToMessage', { count: marker.number })}
                />
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
};

// The rail re-renders on every scroll frame from its own state; without this it
// would also re-render on each of the parent's streaming-chunk renders and
// rebuild every marker preview from scratch.
export const ChatMinimap = React.memo(ChatMinimapComponent);
