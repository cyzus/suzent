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
 * Identity tile. The provider's own colour with its bundled logo, or its
 * initials when it has none.
 */
export const AgentAvatar: React.FC<{
  model?: string | null;
  status?: string;
  className?: string;
}> = ({ model, status, className = 'w-7 h-7 text-[9px]' }) => {
  const visual = getProviderVisualForModel(model ?? undefined);
  const background = visual ? `#${visual.color}` : '#525252';
  const initials = visual ? getProviderInitials(visual.label) : 'AI';
  const active = isSubAgentActive(status);

  return (
    <div className="relative shrink-0">
      <div
        className={`flex items-center justify-center border-2 border-brutal-black dark:border-white rounded-xs font-bold tracking-tight text-white ${className}`}
        style={{ backgroundColor: background }}
        aria-hidden="true"
      >
        {visual?.logoUrl ? (
          <img src={visual.logoUrl} alt="" className="w-3/5 h-3/5 object-contain" />
        ) : (
          initials
        )}
      </div>
      {/* The chat list's running mark, so a live agent reads the same here
          as on its row there; a settled one carries no mark, as in the list. */}
      {active && (
        <span className="absolute -bottom-0.5 -right-0.5 flex rounded-xs ring-2 ring-white dark:ring-zinc-800">
          <ChatStatusMark status="running" decorative />
        </span>
      )}
    </div>
  );
};
