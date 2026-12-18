// Terminal colour and cursor codes left in captured command output: CSI, OSC
// and the two-byte escapes.
// eslint-disable-next-line no-control-regex -- ESC starts every sequence
const ANSI = /\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])/g;

export function stripAnsi(text: string): string {
  return text.replace(ANSI, '');
}
