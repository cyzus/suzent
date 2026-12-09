import { describe, expect, it } from 'vitest';

import { OtpFilter, withoutOtp } from './yubikeyOtp';

const OTP = 'ccccccbcgujhingjrdejhgfnuetrgigvejhhgbkugded';

describe('withoutOtp', () => {
  it('keeps a PIN as typed', () => {
    expect(withoutOtp('123456')).toEqual({ pin: '123456', touched: false });
  });

  it('drops a one-time password typed after the PIN', () => {
    expect(withoutOtp('123456' + OTP)).toEqual({ pin: '123456', touched: true });
  });

  it('leaves short runs of letters alone', () => {
    expect(withoutOtp('hunter12cccc')).toEqual({ pin: 'hunter12cccc', touched: false });
  });
});

describe('OtpFilter', () => {
  it('drops an OTP typed one key at a time, and its Enter', () => {
    const filter = new OtpFilter();
    let field = '';
    let now = 1000;
    let touches = 0;
    for (const key of '12345678') {
      field = filter.accept(field + key, (now += 150)).pin;
    }
    for (const key of OTP) {
      const result = filter.accept(field + key, (now += 8));
      field = result.pin;
      if (result.touched) touches += 1;
    }
    expect(field).toBe('12345678');
    expect(touches).toBe(1);
    expect(filter.swallowEnter((now += 8))).toBe(true);
  });

  it('lets the user type and press Enter again after the burst', () => {
    const filter = new OtpFilter();
    filter.accept('1234' + OTP, 1000);
    expect(filter.accept('12345', 2000)).toEqual({ pin: '12345', touched: false });
    expect(filter.swallowEnter(2100)).toBe(false);
  });
});
