import { showImageMenu } from './ImageContextMenu';
import React, { useCallback, useEffect, useImperativeHandle, useRef } from 'react';

export interface ImageTransform {
  scale: number;
  x: number;
  y: number;
}

export interface ZoomableImageHandle {
  zoomIn: () => void;
  zoomOut: () => void;
  reset: () => void;
  setScale: (scale: number) => void;
}

const ZOOM_STEPS = [1, 1.25, 1.5, 2, 3, 4, 6, 8];

export function nextZoomStep(currentScale: number, direction: 1 | -1): number {
  if (direction > 0) {
    return (
      ZOOM_STEPS.find((step) => step > currentScale + 0.01) ?? ZOOM_STEPS[ZOOM_STEPS.length - 1]
    );
  }
  for (let i = ZOOM_STEPS.length - 1; i >= 0; i -= 1) {
    if (ZOOM_STEPS[i] < currentScale - 0.01) return ZOOM_STEPS[i];
  }
  return ZOOM_STEPS[0];
}

export function zoomImage(
  current: ImageTransform,
  scale: number,
  x: number,
  y: number
): ImageTransform {
  const next = Math.min(8, Math.max(1, scale));
  if (next === 1) return { scale: 1, x: 0, y: 0 };
  const ratio = next / current.scale;
  return { scale: next, x: x - (x - current.x) * ratio, y: y - (y - current.y) * ratio };
}

export function ZoomableImage({
  src,
  alt,
  imageRef,
  controllerRef,
  imageClassName = 'max-h-[calc(100%-2rem)] max-w-[calc(100%-2rem)] object-contain will-change-transform',
  menuTarget,
  onScaleChange,
  onLoadMeta,
  onError,
  onBackdropClick,
}: {
  src: string;
  alt: string;
  imageRef: React.RefObject<HTMLImageElement | null>;
  controllerRef?: React.Ref<ZoomableImageHandle>;
  imageClassName?: string;
  menuTarget?: { name?: string; open?: () => void };
  onScaleChange?: (scale: number) => void;
  onLoadMeta?: (meta: { width: number; height: number }) => void;
  onError?: () => void;
  onBackdropClick?: () => void;
}): React.ReactElement {
  const viewport = useRef<HTMLDivElement>(null);
  const transform = useRef<ImageTransform>({ scale: 1, x: 0, y: 0 });
  const reportedScale = useRef<number>(1);
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const backdropTap = useRef<{ id: number; x: number; y: number } | null>(null);
  const frameId = useRef<number | null>(null);
  const geometry = useRef({ left: 0, top: 0, width: 0, height: 0, imageWidth: 0, imageHeight: 0 });

  const onScaleChangeRef = useRef(onScaleChange);
  onScaleChangeRef.current = onScaleChange;
  const onLoadMetaRef = useRef(onLoadMeta);
  onLoadMetaRef.current = onLoadMeta;

  const paint = useCallback((): void => {
    if (frameId.current !== null) return;
    frameId.current = requestAnimationFrame(() => {
      frameId.current = null;
      const { x, y, scale } = transform.current;
      if (imageRef.current) {
        imageRef.current.style.transform = `translate3d(${x}px, ${y}px, 0) scale(${scale})`;
      }
      if (viewport.current) {
        viewport.current.style.cursor =
          scale > 1 ? (pointers.current.size > 0 ? 'grabbing' : 'grab') : 'zoom-in';
      }
    });
  }, [imageRef]);

  const update = useCallback(
    (next: ImageTransform): void => {
      const { width, height, imageWidth, imageHeight } = geometry.current;
      const maxX = Math.max(0, (imageWidth * next.scale - width) / 2);
      const maxY = Math.max(0, (imageHeight * next.scale - height) / 2);
      transform.current = {
        ...next,
        x: Math.max(-maxX, Math.min(maxX, next.x)),
        y: Math.max(-maxY, Math.min(maxY, next.y)),
      };
      if (Math.abs(transform.current.scale - reportedScale.current) > 0.001) {
        reportedScale.current = transform.current.scale;
        onScaleChangeRef.current?.(transform.current.scale);
      }
      paint();
    },
    [paint]
  );

  const measure = useCallback((): void => {
    const rect = viewport.current?.getBoundingClientRect();
    const element = imageRef.current;
    if (!rect || !element) return;
    geometry.current = {
      left: rect.left,
      top: rect.top,
      width: rect.width,
      height: rect.height,
      imageWidth: element.offsetWidth,
      imageHeight: element.offsetHeight,
    };
    update(transform.current);
  }, [imageRef, update]);

  const zoom = useCallback(
    (scale: number, clientX: number, clientY: number): void => {
      const rect = geometry.current;
      update(
        zoomImage(
          transform.current,
          scale,
          clientX - rect.left - rect.width / 2,
          clientY - rect.top - rect.height / 2
        )
      );
    },
    [update]
  );

  const zoomAtCenter = useCallback(
    (scale: number): void => {
      update(zoomImage(transform.current, scale, 0, 0));
    },
    [update]
  );

  useImperativeHandle(
    controllerRef,
    () => ({
      zoomIn: () => zoomAtCenter(nextZoomStep(transform.current.scale, 1)),
      zoomOut: () => zoomAtCenter(nextZoomStep(transform.current.scale, -1)),
      reset: () => zoomAtCenter(1),
      setScale: (scale: number) => zoomAtCenter(scale),
    }),
    [zoomAtCenter]
  );

  useEffect(() => {
    const element = viewport.current;
    if (!element) return;
    transform.current = { scale: 1, x: 0, y: 0 };
    reportedScale.current = 1;
    onScaleChangeRef.current?.(1);
    pointers.current.clear();
    backdropTap.current = null;
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    if (imageRef.current) observer.observe(imageRef.current);
    const wheel = (event: WheelEvent): void => {
      event.preventDefault();
      const delta =
        event.deltaY *
        (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? geometry.current.height : 1);
      zoom(transform.current.scale * Math.exp(-delta * 0.003), event.clientX, event.clientY);
    };
    element.addEventListener('wheel', wheel, { passive: false });
    return () => {
      element.removeEventListener('wheel', wheel);
      observer.disconnect();
      if (frameId.current !== null) cancelAnimationFrame(frameId.current);
      frameId.current = null;
    };
  }, [src, imageRef, measure, zoom]);

  const release = (event: React.PointerEvent<HTMLDivElement>, cancelled = false): void => {
    pointers.current.delete(event.pointerId);
    const tap = backdropTap.current;
    if (tap && tap.id === event.pointerId) {
      backdropTap.current = null;
      if (
        !cancelled &&
        transform.current.scale <= 1 &&
        Math.hypot(event.clientX - tap.x, event.clientY - tap.y) < 6
      ) {
        onBackdropClick?.();
      }
    }
    paint();
  };

  return (
    <div
      ref={viewport}
      className="absolute inset-0 flex h-full w-full touch-none items-center justify-center overflow-hidden select-none"
      onDoubleClick={(event) => {
        if (event.target === viewport.current && onBackdropClick) return;
        zoom(transform.current.scale > 1 ? 1 : 2, event.clientX, event.clientY);
      }}
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        backdropTap.current =
          event.target === viewport.current && pointers.current.size === 0
            ? { id: event.pointerId, x: event.clientX, y: event.clientY }
            : null;
        event.currentTarget.setPointerCapture(event.pointerId);
        pointers.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
        paint();
      }}
      onPointerMove={(event) => {
        const previous = pointers.current.get(event.pointerId);
        if (!previous) return;
        const before = [...pointers.current.values()];
        pointers.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
        const after = [...pointers.current.values()];
        if (before.length === 2) {
          backdropTap.current = null;
          const distance = (points: typeof before): number =>
            Math.hypot(points[0].x - points[1].x, points[0].y - points[1].y);
          const oldDistance = distance(before);
          if (oldDistance > 0)
            zoom(
              (transform.current.scale * distance(after)) / oldDistance,
              (after[0].x + after[1].x) / 2,
              (after[0].y + after[1].y) / 2
            );
        } else if (transform.current.scale > 1) {
          update({
            ...transform.current,
            x: transform.current.x + event.clientX - previous.x,
            y: transform.current.y + event.clientY - previous.y,
          });
        }
      }}
      onPointerUp={(event) => release(event, false)}
      onPointerCancel={(event) => release(event, true)}
      onLostPointerCapture={(event) => release(event, true)}
      style={{ cursor: 'zoom-in' }}
    >
      <img
        ref={imageRef}
        src={src}
        alt={alt}
        onContextMenu={(e) => showImageMenu(e, { src, ...menuTarget })}
        draggable={false}
        onLoad={(event) => {
          measure();
          const img = event.currentTarget;
          if (img.naturalWidth > 0 && img.naturalHeight > 0) {
            onLoadMetaRef.current?.({ width: img.naturalWidth, height: img.naturalHeight });
          }
        }}
        onError={() => onError?.()}
        className={imageClassName}
      />
    </div>
  );
}
