/**
 * What to do when the user opens Suzent while it is already running.
 *
 * The launch they just made exits at once on the single-instance lock and
 * hands over to this instance. While this instance is quitting, starting a
 * backend here is cancelled by the quit and the launch is lost, so the app is
 * opened again once the quit finishes instead.
 */
export type SecondInstanceAction = 'reveal' | 'relaunch-after-quit' | 'ignore';

export function decideSecondInstance(
  exiting: boolean,
  relaunching: boolean
): SecondInstanceAction {
  // Restart and the updater already open the app again after they quit.
  if (relaunching) return 'ignore';
  if (exiting) return 'relaunch-after-quit';
  return 'reveal';
}
