import type { A2UIComponent, A2UISurface } from '../types/a2ui';

/**
 * Turn a submitted question form into the message the user sends.
 *
 * Regent's question forms outlive the turn that asked them, so their answer
 * arrives as an ordinary message. The form's fields are named by their
 * question, which lets the message read as "question: answer". A question left
 * blank says so with `skipped`, so it cannot be mistaken for a lost answer.
 */
export function formatQuestionAnswer(context: Record<string, unknown>, skipped: string): string {
  if (typeof context.button_label === 'string' && context.button_label.trim()) {
    return context.button_label.trim();
  }
  return Object.entries(context)
    .filter(([key]) => key !== 'button_label' && key !== 'surface_id')
    .map(([question, value]) => {
      const answer = Array.isArray(value) ? value.join(', ') : String(value ?? '').trim();
      return `${question}: ${answer || skipped}`;
    })
    .join('\n');
}

function componentHasQuestionAction(component: A2UIComponent | undefined | null): boolean {
  if (!component || typeof component !== 'object') return false;
  if (
    (component.type === 'form' || component.type === 'button') &&
    component.action === 'submit_question'
  ) {
    return true;
  }
  if ('children' in component && Array.isArray(component.children)) {
    return component.children.some((child) => componentHasQuestionAction(child));
  }
  return false;
}

/**
 * True for ask_question surfaces (live deferred prompts, Regent async forms, or
 * legacy question surfaces previously persisted in localStorage). These belong
 * inline in the conversation, never in the persistent Canvas sidebar.
 */
export function isQuestionSurface(surface: A2UISurface | null | undefined): boolean {
  if (!surface || typeof surface !== 'object') return false;
  if (surface.deferred) return true;
  if (componentHasQuestionAction(surface.component)) return true;
  if (typeof surface.id === 'string' && surface.id.startsWith('question_')) return true;
  return false;
}

/** A question form is known by what it asks first; its id is internal. */
export function questionLabel(surface: A2UISurface): string | undefined {
  return surface.component.type === 'form' ? surface.component.fields?.[0]?.label : undefined;
}

/**
 * React key for a surface's renderer. Each asking of a question form starts
 * blank, even under a reused id; other surfaces keep their state across updates.
 */
export function surfaceRendererKey(surface: A2UISurface): string {
  return isQuestionSurface(surface) ? `${surface.id}:${surface.rev ?? ''}` : surface.id;
}

/** A question form the user has since replied to, so it should not be offered again. */
export function isAnsweredQuestion(surface: A2UISurface, repliedTo: boolean): boolean {
  return (
    repliedTo && surface.component.type === 'form' && surface.component.action === 'submit_question'
  );
}
