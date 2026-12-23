import React from 'react';
import type { A2UIImage } from '../../../types/a2ui';

interface Props {
  component: A2UIImage;
}

const ASPECT_CLASSES: Record<NonNullable<A2UIImage['aspect']>, string> = {
  auto: 'w-full h-auto object-contain',
  square: 'w-full aspect-square object-cover',
  video: 'w-full aspect-video object-cover',
  wide: 'w-full aspect-[16/9] object-cover',
  portrait: 'w-full aspect-[3/4] object-cover',
};

export function isSafeImageSrc(src: string): boolean {
  const trimmed = src.trim();
  if (!trimmed) return false;
  return /^(https?:\/\/|data:image\/|blob:|\/(?!\/))/i.test(trimmed);
}

export const A2UIImageComponent: React.FC<Props> = ({ component }) => {
  if (!isSafeImageSrc(component.src)) return null;
  const aspectCls = ASPECT_CLASSES[component.aspect ?? 'auto'] ?? ASPECT_CLASSES.auto;

  return (
    <figure className="m-0 flex flex-col gap-2">
      <div className="overflow-hidden border border-neutral-200 bg-neutral-50 dark:border-zinc-700 dark:bg-zinc-900">
        <img
          src={component.src.trim()}
          alt={component.alt ?? component.caption ?? ''}
          loading="lazy"
          className={`block ${aspectCls}`}
        />
      </div>
      {(component.caption || component.subtitle) && (
        <figcaption className="flex flex-col gap-0.5 text-center">
          {component.caption && (
            <span className="text-[13px] font-semibold leading-snug text-brutal-black dark:text-neutral-100">
              {component.caption}
            </span>
          )}
          {component.subtitle && (
            <span className="text-xs leading-snug text-neutral-500 dark:text-zinc-400">
              {component.subtitle}
            </span>
          )}
        </figcaption>
      )}
    </figure>
  );
};
