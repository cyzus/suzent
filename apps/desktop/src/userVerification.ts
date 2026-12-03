/**
 * Asks the operating system to confirm the person at the computer before a
 * sensitive identity action (showing the recovery phrase, removing a device).
 */

import { execFile } from 'node:child_process';
import { systemPreferences } from 'electron';

export type Verification = 'verified' | 'denied' | 'unavailable';

const TIMEOUT_MS = 120_000;

// Windows Hello through the WinRT UserConsentVerifier. The reason arrives in
// an environment variable so it is never parsed as script.
const WINDOWS_HELLO = `
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation\`1'
} | Select-Object -First 1
function Await($operation, [Type]$type) {
  $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
  $task.Wait(-1) | Out-Null
  $task.Result
}
$verifier = [Windows.Security.Credentials.UI.UserConsentVerifier,Windows.Security.Credentials.UI,ContentType=WindowsRuntime]
$availability = Await ($verifier::CheckAvailabilityAsync()) ([Windows.Security.Credentials.UI.UserConsentVerifierAvailability])
if ($availability -ne 'Available') { 'unavailable'; exit }
$result = Await ($verifier::RequestVerificationAsync($env:SUZENT_VERIFY_REASON)) ([Windows.Security.Credentials.UI.UserConsentVerificationResult])
if ($result -eq 'Verified') { 'verified' } else { 'denied' }
`;

function windowsHello(reason: string): Promise<Verification> {
  return new Promise((resolve) => {
    execFile(
      'powershell.exe',
      ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', WINDOWS_HELLO],
      {
        env: { ...process.env, SUZENT_VERIFY_REASON: reason },
        timeout: TIMEOUT_MS,
        windowsHide: true,
      },
      (error, stdout) => {
        const answer = String(stdout).trim().split(/\r?\n/).pop();
        if (error || (answer !== 'verified' && answer !== 'denied')) {
          resolve('unavailable');
          return;
        }
        resolve(answer);
      }
    );
  });
}

export async function verifyUser(reason: string): Promise<Verification> {
  const text = reason.slice(0, 200) || 'confirm it is you';
  if (process.platform === 'darwin') {
    if (!systemPreferences.canPromptTouchID()) return 'unavailable';
    try {
      await systemPreferences.promptTouchID(text);
      return 'verified';
    } catch {
      return 'denied';
    }
  }
  if (process.platform === 'win32') return windowsHello(text);
  return 'unavailable';
}
