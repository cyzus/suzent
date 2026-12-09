// A YubiKey touched while no signature is waiting types a Yubico OTP: 32 to 64
// modhex characters, then Enter, into whatever field has focus.
const OTP_TAIL = /[cbdefghijklnrtuv]{32,64}$/;
// The key types far faster than this; a person pausing longer is typing again.
const BURST_MS = 300;

/** The PIN typed so far, without a one-time password the YubiKey typed after it. */
export function withoutOtp(value: string): { pin: string; touched: boolean } {
  const match = OTP_TAIL.exec(value);
  if (!match) return { pin: value, touched: false };
  return { pin: value.slice(0, match.index), touched: true };
}

/**
 * Keeps a YubiKey's OTP out of a PIN field as it arrives one keystroke at a
 * time: once the OTP shows, the rest of its characters and its Enter are dropped.
 */
export class OtpFilter {
  private pin = '';
  private swallowUntil = 0;

  /** The PIN to keep for what the field now holds, and whether this change revealed a touch. */
  accept(value: string, now: number = Date.now()): { pin: string; touched: boolean } {
    if (now < this.swallowUntil) {
      this.swallowUntil = now + BURST_MS;
      return { pin: this.pin, touched: false };
    }
    const typed = withoutOtp(value);
    this.pin = typed.pin;
    if (typed.touched) this.swallowUntil = now + BURST_MS;
    return typed;
  }

  /** Whether an Enter is the end of an OTP, not the user's. */
  swallowEnter(now: number = Date.now()): boolean {
    const swallow = now < this.swallowUntil;
    this.swallowUntil = 0;
    return swallow;
  }

  reset(): void {
    this.pin = '';
    this.swallowUntil = 0;
  }
}
