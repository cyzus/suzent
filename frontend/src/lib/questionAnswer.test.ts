import { describe, expect, it } from 'vitest';
import {
  formatQuestionAnswer,
  isAnsweredQuestion,
  isQuestionSurface,
  surfaceRendererKey,
} from './questionAnswer';
import type { A2UISurface } from '../types/a2ui';

describe('formatQuestionAnswer', () => {
  it('reads as question and answer, one per line', () => {
    expect(
      formatQuestionAnswer(
        {
          '用哪个配色？': '暖色',
          'Which days?': ['Mon', 'Wed'],
          surface_id: 'question_x',
        },
        '(skipped)'
      )
    ).toBe('用哪个配色？: 暖色\nWhich days?: Mon, Wed');
  });

  it('uses a clicked button label as the answer', () => {
    expect(formatQuestionAnswer({ button_label: 'Approve', note: 'x' }, '(skipped)')).toBe(
      'Approve'
    );
  });
});

describe('blank answers and repeated forms', () => {
  it('marks a question left blank as skipped', () => {
    expect(formatQuestionAnswer({ 'A?': '', 'B?': [] }, '（跳过）')).toBe(
      'A?: （跳过）\nB?: （跳过）'
    );
  });

  it('starts each asking of a form afresh but keeps other surfaces across updates', () => {
    const at = (rev: number, action: string): A2UISurface => ({
      id: 'question_'.slice(0, action === 'submit_question' ? undefined : 1),
      rev,
      component: { type: 'form', action, fields: [] },
    });
    expect(surfaceRendererKey(at(1, 'submit_question'))).not.toBe(
      surfaceRendererKey(at(2, 'submit_question'))
    );
    expect(surfaceRendererKey(at(1, 'save'))).toBe(surfaceRendererKey(at(2, 'save')));
  });
});

describe('isAnsweredQuestion', () => {
  const surface = (action: string): A2UISurface => ({
    id: 'question_palette',
    component: { type: 'form', action, fields: [] } as unknown as A2UISurface['component'],
  });

  it('treats a question form as answered once the user has replied', () => {
    expect(isAnsweredQuestion(surface('submit_question'), true)).toBe(true);
    expect(isAnsweredQuestion(surface('submit_question'), false)).toBe(false);
  });

  it('leaves other forms alone', () => {
    expect(isAnsweredQuestion(surface('save_settings'), true)).toBe(false);
  });
});

describe('isQuestionSurface', () => {
  it('detects deferred, submit_question form, nested submit_question button, and question_ id surfaces', () => {
    expect(
      isQuestionSurface({
        id: 'custom_id',
        deferred: true,
        component: { type: 'text', content: 'hi' },
      })
    ).toBe(true);
    expect(
      isQuestionSurface({
        id: 'custom_form',
        component: { type: 'form', action: 'submit_question', fields: [] },
      })
    ).toBe(true);
    expect(
      isQuestionSurface({
        id: 'legacy_card',
        component: {
          type: 'card',
          children: [{ type: 'button', label: 'Yes', action: 'submit_question' }],
        },
      })
    ).toBe(true);
    expect(
      isQuestionSurface({
        id: 'question_theme_choice',
        component: { type: 'card', children: [] },
      })
    ).toBe(true);
  });

  it('does not flag ordinary canvas dashboards or forms', () => {
    expect(
      isQuestionSurface({
        id: 'build_report',
        component: { type: 'html', html: '<h1>Report</h1>' },
      })
    ).toBe(false);
    expect(
      isQuestionSurface({
        id: 'settings_form',
        component: { type: 'form', action: 'save_settings', fields: [] },
      })
    ).toBe(false);
  });
});
