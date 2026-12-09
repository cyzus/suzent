import { describe, expect, it } from 'vitest';

import { withoutOtp } from './yubikeyOtp';

const OTP = 'ccccccbcgujhingjrdejhgfnuetrgigvejhhgbkugded';

describe('withoutOtp', () => {
  it('keeps a PIN as typed', () => {
    expect(withoutOtp('123456')).toEqual({ pin: '123456', touched: false });
  });

  it('drops a one-time password typed after the PIN', () => {
    expect(withoutOtp('123456' + OTP)).toEqual({ pin: '123456', touched: true });
    expect(withoutOtp('123456' + OTP.slice(0, 32))).toEqual({ pin: '123456', touched: true });
  });

  it('leaves short runs of letters alone', () => {
    expect(withoutOtp('hunter12cccc')).toEqual({ pin: 'hunter12cccc', touched: false });
  });
});
