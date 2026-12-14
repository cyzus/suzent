export interface AbortDeadline {
  /** Whether the deadline passed and aborted the controller. */
  readonly expired: boolean;
  clear(): void;
}

/** Abort `controller` once `ms` pass, unless cleared first. */
export function abortAfter(controller: AbortController, ms: number): AbortDeadline {
  let expired = false;
  const timer = setTimeout(() => {
    expired = true;
    controller.abort();
  }, ms);
  return {
    get expired() {
      return expired;
    },
    clear: () => clearTimeout(timer),
  };
}
