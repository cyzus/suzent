/**
 * Shared identity vocabulary for the sub-agent surfaces.
 *
 * The list and the detail panel should introduce an agent the same way, so the
 * avatar and the tool label live here rather than being reinvented per view.
 */
import React from 'react';
import { getProviderInitials, getProviderVisualForModel } from '../../lib/providerVisuals';
import { isSubAgentActive } from '../chat/subAgentStatus';
import { ChatStatusMark } from '../ChatStatusMark';

/**
 * Identity tile. Monochrome provider silhouette on a neutral hairline square,
 * or initials when no bundled logo exists.
 */
export const AgentAvatar: React.FC<{
  model?: string | null;
  status?: string;
  className?: string;
}> = ({ model, status, className = 'w-6 h-6 text-[9px]' }) => {
  const visual = getProviderVisualForModel(model ?? undefined);
  const initials = visual ? getProviderInitials(visual.label) : 'AI';
  const active = isSubAgentActive(status);
  const isBundledRaster =
    !!visual?.logoUrl &&
    (visual.id === 'litellm_proxy' || /\.png(?:$|\?)|^data:image\/png/i.test(visual.logoUrl));

  return (
    <div className="relative shrink-0">
      <div
        className={`flex items-center justify-center border border-neutral-200 bg-neutral-100/80 font-semibold tracking-tight text-neutral-600 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300 ${className}`}
        aria-hidden="true"
      >
        {visual?.logoUrl ? (
          <img
            src={visual.logoUrl}
            alt=""
            className={`w-3/5 h-3/5 object-contain ${
              isBundledRaster
                ? 'grayscale opacity-80 dark:opacity-90'
                : 'brightness-0 opacity-75 dark:brightness-100 dark:opacity-85'
            }`}
          />
        ) : (
          initials
        )}
      </div>
      {/* The chat list's running mark, so a live agent reads the same here
          as on its row there; a settled one carries no mark, as in the list. */}
      {active && (
        <span className="absolute -bottom-0.5 -right-0.5 flex rounded-xs ring-2 ring-white dark:ring-zinc-900">
          <ChatStatusMark status="running" decorative />
        </span>
      )}
    </div>
  );
};
