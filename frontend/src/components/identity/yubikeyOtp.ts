// A YubiKey touched while no signature is waiting types a Yubico OTP: 32 to 64
// modhex characters, then Enter, into whatever field has focus.
const OTP_TAIL = /[cbdefghijklnrtuv]{32,64}$/;

/** The PIN typed so far, without a one-time password the YubiKey typed after it. */
export function withoutOtp(value: string): { pin: string; touched: boolean } {
  const match = OTP_TAIL.exec(value);
  if (!match) return { pin: value, touched: false };
  return { pin: value.slice(0, match.index), touched: true };
}
