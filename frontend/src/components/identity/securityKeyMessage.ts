import type { useI18n } from '../../i18n';
import { SecurityKeyError } from '../../lib/api';

type Translate = ReturnType<typeof useI18n>['t'];

/** A security key failure in the user's language, from its code. */
export function securityKeyMessage(t: Translate, err: unknown): string {
  if (err instanceof SecurityKeyError && err.code) {
    const key = `identity.securityKeyError_${err.code}`;
    const text = t(key, { attempts: String(err.attempts ?? '?') });
    if (text !== key) return text;
  }
  return err instanceof Error ? err.message : String(err);
}
