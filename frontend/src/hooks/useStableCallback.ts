import { useCallback, useLayoutEffect, useRef } from 'react';

/**
 * A function whose identity never changes but always runs the latest `fn`.
 *
 * For handlers passed into memoised children: a `useCallback` whose deps move
 * on every keystroke or streamed token hands every row a new prop and undoes
 * the memo. Only for event handlers; calling the result during render would
 * see the previous render's `fn`.
 */
export function useStableCallback<Args extends unknown[], R>(
  fn: (...args: Args) => R
): (...args: Args) => R {
  const ref = useRef(fn);
  useLayoutEffect(() => {
    ref.current = fn;
  });
  return useCallback((...args: Args) => ref.current(...args), []);
}
