import type { JSX } from 'react';
/**
 * Daily Logs Panel Component
 * Calendar-first browser for daily memory logs: a monthly calendar grid and
 * quick date index on the left paired with an editorial reading sheet on the right.
 */

import { useState, useEffect, useMemo } from 'react';
import {
  CalendarDaysIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
} from '@heroicons/react/24/outline';
import { memoryApi } from '../../lib/memoryApi';
import { useI18n } from '../../i18n';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { MemoryMarkdown } from './MemoryMarkdown';

interface CalendarDayCell {
  key: string;
  day: number;
  inCurrentMonth: boolean;
}

function toDateKey(year: number, monthIndex: number, day: number): string {
  const m = String(monthIndex + 1).padStart(2, '0');
  const d = String(day).padStart(2, '0');
  return `${year}-${m}-${d}`;
}

function parseDateKey(dateStr: string): { year: number; monthIndex: number; day: number } | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dateStr);
  if (!match) return null;
  return {
    year: Number(match[1]),
    monthIndex: Number(match[2]) - 1,
    day: Number(match[3]),
  };
}

function getTodayKey(): string {
  const now = new Date();
  return toDateKey(now.getFullYear(), now.getMonth(), now.getDate());
}

/** Build a Monday-first 6-week (or 5-week) calendar grid for the given month. */
function buildMonthGrid(year: number, monthIndex: number): CalendarDayCell[] {
  const firstDay = new Date(year, monthIndex, 1);
  // Convert JS Sunday=0..Saturday=6 into Monday=0..Sunday=6.
  const leadingEmpty = (firstDay.getDay() + 6) % 7;
  const daysInMonth = new Date(year, monthIndex + 1, 0).getDate();
  const prevMonthDays = new Date(year, monthIndex, 0).getDate();
  const prevYear = monthIndex === 0 ? year - 1 : year;
  const prevMonth = monthIndex === 0 ? 11 : monthIndex - 1;
  const nextYear = monthIndex === 11 ? year + 1 : year;
  const nextMonth = monthIndex === 11 ? 0 : monthIndex + 1;

  const cells: CalendarDayCell[] = [];

  for (let i = leadingEmpty - 1; i >= 0; i--) {
    const day = prevMonthDays - i;
    cells.push({ key: toDateKey(prevYear, prevMonth, day), day, inCurrentMonth: false });
  }

  for (let day = 1; day <= daysInMonth; day++) {
    cells.push({ key: toDateKey(year, monthIndex, day), day, inCurrentMonth: true });
  }

  const trailingCount = (7 - (cells.length % 7)) % 7;
  for (let day = 1; day <= trailingCount; day++) {
    cells.push({ key: toDateKey(nextYear, nextMonth, day), day, inCurrentMonth: false });
  }

  return cells;
}

function formatRelativeLabel(
  dateStr: string,
  locale: string,
  t: (key: string, params?: Record<string, string>) => string
): string {
  const parsed = parseDateKey(dateStr);
  if (!parsed) return dateStr;
  const date = new Date(parsed.year, parsed.monthIndex, parsed.day);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const diff = Math.floor((today.getTime() - date.getTime()) / (1000 * 60 * 60 * 24));

  if (diff === 0) return t('dailyLogs.today');
  if (diff === 1) return t('dailyLogs.yesterday');
  if (diff > 1 && diff < 7) return t('dailyLogs.daysAgo', { count: String(diff) });

  return date.toLocaleDateString(locale, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
  });
}

function formatFullHeading(dateStr: string, locale: string): string {
  const parsed = parseDateKey(dateStr);
  if (!parsed) return dateStr;
  const date = new Date(parsed.year, parsed.monthIndex, parsed.day);
  return date.toLocaleDateString(locale, {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    weekday: 'long',
  });
}

function formatMonthTitle(year: number, monthIndex: number, locale: string): string {
  const date = new Date(year, monthIndex, 1);
  return date.toLocaleDateString(locale, { year: 'numeric', month: 'long' });
}

function weekdayHeaders(locale: string): string[] {
  // 2026-01-05 is a Monday; iterate Mon..Sun using Intl so both zh-CN and en stay natural.
  const base = new Date(2026, 0, 5);
  const isZh = locale.toLowerCase().startsWith('zh');
  return Array.from({ length: 7 }, (_, i) => {
    const d = new Date(base.getFullYear(), base.getMonth(), base.getDate() + i);
    const label = d.toLocaleDateString(locale, { weekday: isZh ? 'narrow' : 'short' });
    return isZh ? label : label.slice(0, 2);
  });
}

function LogContentArea({
  loading,
  error,
  content,
}: {
  loading: boolean;
  error: string | null;
  content: string | null;
}): JSX.Element | null {
  const { t } = useI18n();
  if (loading) {
    return (
      <div className="p-10 text-center">
        <div className="mx-auto mb-2 h-4 w-4 animate-spin rounded-full border-2 border-neutral-600 border-t-transparent dark:border-neutral-300 dark:border-t-transparent" />
        <p className="text-xs font-medium text-neutral-500 dark:text-neutral-400">
          {t('dailyLogs.loading')}
        </p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="p-6">
        <p className="font-mono text-sm text-brutal-red">{error}</p>
      </div>
    );
  }

  if (content) {
    return (
      <MemoryMarkdown
        content={content}
        variant="document"
        className="max-h-[66vh] overflow-y-auto p-6 text-neutral-800 scrollbar-thin dark:text-neutral-200"
      />
    );
  }

  return null;
}

export const DailyLogsPanel: React.FC = () => {
  const { t, locale } = useI18n();
  const [dates, setDates] = useState<string[]>([]);
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const [viewMonth, setViewMonth] = useState<{ year: number; monthIndex: number }>(() => {
    const now = new Date();
    return { year: now.getFullYear(), monthIndex: now.getMonth() };
  });
  const [content, setContent] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [listLoading, setListLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const todayKey = useMemo(() => getTodayKey(), []);
  const dateSet = useMemo(() => new Set(dates), [dates]);
  const weekdays = useMemo(() => weekdayHeaders(locale), [locale]);
  const monthCells = useMemo(
    () => buildMonthGrid(viewMonth.year, viewMonth.monthIndex),
    [viewMonth.year, viewMonth.monthIndex]
  );

  const currentMonthPrefix = `${viewMonth.year}-${String(viewMonth.monthIndex + 1).padStart(2, '0')}-`;
  const monthDates = useMemo(
    () => dates.filter((d) => d.startsWith(currentMonthPrefix)),
    [dates, currentMonthPrefix]
  );

  const selectedIndex = selectedDate ? dates.indexOf(selectedDate) : -1;
  // `dates` is newest-first: newer entry is index - 1, older entry is index + 1.
  const newerDate = selectedIndex > 0 ? dates[selectedIndex - 1] : null;
  const olderDate =
    selectedIndex >= 0 && selectedIndex < dates.length - 1 ? dates[selectedIndex + 1] : null;

  const loadLog = async (date: string) => {
    setSelectedDate(date);
    const parsed = parseDateKey(date);
    if (parsed) {
      setViewMonth({ year: parsed.year, monthIndex: parsed.monthIndex });
    }
    setLoading(true);
    setError(null);
    try {
      const result = await memoryApi.getDailyLog(date);
      setContent(result.content);
    } catch (err) {
      setContent(null);
      setError(err instanceof Error ? err.message : t('dailyLogs.loadLogFailed'));
    } finally {
      setLoading(false);
    }
  };

  const loadDates = async () => {
    setListLoading(true);
    setError(null);
    try {
      const result = await memoryApi.listDailyLogs();
      setDates(result.dates);
      if (result.dates.length > 0) {
        void loadLog(result.dates[0]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : t('dailyLogs.loadDatesFailed'));
    } finally {
      setListLoading(false);
    }
  };

  useEffect(() => {
    void loadDates();
  }, []);

  const shiftMonth = (delta: number) => {
    setViewMonth((prev) => {
      const next = new Date(prev.year, prev.monthIndex + delta, 1);
      return { year: next.getFullYear(), monthIndex: next.getMonth() };
    });
  };

  if (listLoading) {
    return (
      <div className="border border-neutral-200 bg-white p-6 dark:border-zinc-700 dark:bg-zinc-800">
        <div className="flex items-center gap-3">
          <div className="h-4 w-4 animate-spin rounded-full border-2 border-neutral-600 border-t-transparent dark:border-neutral-300 dark:border-t-transparent" />
          <span className="text-xs font-medium text-neutral-600 dark:text-neutral-300">
            {t('dailyLogs.loading')}
          </span>
        </div>
      </div>
    );
  }

  if (error && dates.length === 0) {
    return (
      <div className="border border-neutral-200 bg-white p-6 dark:border-zinc-700 dark:bg-zinc-800">
        <h3 className="mb-2 text-base font-semibold text-neutral-900 dark:text-white">
          {t('common.error')}
        </h3>
        <p className="mb-4 font-mono text-sm text-neutral-700 dark:text-neutral-300">{error}</p>
        <BrutalButton surface="flat" size="sm" onClick={() => void loadDates()}>
          {t('common.retry')}
        </BrutalButton>
      </div>
    );
  }

  if (dates.length === 0) {
    return (
      <div className="border border-neutral-200 bg-white p-12 text-center dark:border-zinc-700 dark:bg-zinc-800">
        <CalendarDaysIcon
          className="mx-auto mb-3 h-7 w-7 text-neutral-300 dark:text-zinc-600"
          aria-hidden="true"
        />
        <h4 className="mb-1.5 text-base font-semibold text-neutral-900 dark:text-white">
          {t('dailyLogs.emptyTitle')}
        </h4>
        <p className="mx-auto max-w-md text-sm text-neutral-500 dark:text-neutral-400">
          {t('dailyLogs.emptyDesc')}
        </p>
      </div>
    );
  }

  const listDates = monthDates.length > 0 ? monthDates : dates.slice(0, 8);
  const showingFallbackRecent = monthDates.length === 0;

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-12 lg:items-start">
      {/* Left: Calendar + Quick Index */}
      <aside className="space-y-4 lg:col-span-4">
        <div className="border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-800">
          {/* Calendar Header */}
          <div className="flex items-center justify-between gap-2 border-b border-neutral-200 px-3.5 py-2.5 dark:border-zinc-700">
            <div className="min-w-0">
              <div className="truncate text-sm font-semibold text-neutral-900 dark:text-white">
                {formatMonthTitle(viewMonth.year, viewMonth.monthIndex, locale)}
              </div>
              <div className="mt-0.5 font-mono text-[10px] text-neutral-500 dark:text-neutral-400">
                {t('dailyLogs.entries', { count: String(dates.length) })} ·{' '}
                {t('dailyLogs.monthEntries', { count: String(monthDates.length) })}
              </div>
            </div>
            <div className="flex shrink-0 items-center gap-0.5">
              {dates[0] && selectedDate !== dates[0] && (
                <button
                  type="button"
                  onClick={() => void loadLog(dates[0])}
                  className="mr-1 border border-neutral-200 px-1.5 py-0.5 text-[11px] font-medium text-neutral-600 transition-colors hover:border-neutral-400 hover:bg-neutral-50 hover:text-neutral-900 dark:border-zinc-700 dark:text-neutral-300 dark:hover:border-zinc-500 dark:hover:bg-zinc-700 dark:hover:text-white"
                >
                  {t('dailyLogs.latest')}
                </button>
              )}
              <BrutalIconButton
                onClick={() => shiftMonth(-1)}
                label={t('dailyLogs.prevMonth')}
                className="h-7 w-7"
              >
                <ChevronLeftIcon className="h-4 w-4" aria-hidden="true" />
              </BrutalIconButton>
              <BrutalIconButton
                onClick={() => shiftMonth(1)}
                label={t('dailyLogs.nextMonth')}
                className="h-7 w-7"
              >
                <ChevronRightIcon className="h-4 w-4" aria-hidden="true" />
              </BrutalIconButton>
            </div>
          </div>

          {/* Weekday Row + Day Grid */}
          <div className="p-3">
            <div className="mb-1.5 grid grid-cols-7 text-center">
              {weekdays.map((dayName) => (
                <div
                  key={dayName}
                  className="py-1 font-mono text-[10px] font-semibold uppercase text-neutral-400 dark:text-neutral-500"
                >
                  {dayName}
                </div>
              ))}
            </div>

            <div className="grid grid-cols-7 gap-0.5">
              {monthCells.map((cell) => {
                const hasLog = dateSet.has(cell.key);
                const isSelected = selectedDate === cell.key;
                const isToday = cell.key === todayKey;

                return (
                  <button
                    key={cell.key}
                    type="button"
                    disabled={!hasLog}
                    onClick={() => hasLog && void loadLog(cell.key)}
                    aria-pressed={isSelected}
                    title={cell.key}
                    className={`relative flex h-9 flex-col items-center justify-center font-mono text-xs tabular-nums transition-colors ${
                      isSelected
                        ? 'bg-neutral-900 font-semibold text-white dark:bg-zinc-100 dark:text-zinc-900'
                        : hasLog
                          ? cell.inCurrentMonth
                            ? 'font-medium text-neutral-900 hover:bg-neutral-100 dark:text-neutral-100 dark:hover:bg-zinc-700'
                            : 'text-neutral-500 hover:bg-neutral-100 dark:text-neutral-400 dark:hover:bg-zinc-700'
                          : cell.inCurrentMonth
                            ? 'cursor-default text-neutral-300 dark:text-zinc-600'
                            : 'cursor-default text-neutral-200 dark:text-zinc-700/60'
                    } ${
                      isToday && !isSelected
                        ? 'border border-neutral-400 dark:border-zinc-500'
                        : 'border border-transparent'
                    }`}
                  >
                    <span className="leading-none">{cell.day}</span>
                    {hasLog && (
                      <span
                        aria-hidden="true"
                        className={`mt-1 h-1 w-1 rounded-full ${
                          isSelected
                            ? 'bg-white dark:bg-zinc-900'
                            : 'bg-neutral-700 dark:bg-zinc-300'
                        }`}
                      />
                    )}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Month / Recent Quick Jump List */}
          <div className="border-t border-neutral-200 dark:border-zinc-700">
            <div className="flex items-center justify-between px-3.5 py-2 text-[10px] font-semibold uppercase tracking-wide text-neutral-400 dark:text-neutral-500">
              <span>
                {showingFallbackRecent
                  ? t('dailyLogs.recentEntries')
                  : t('dailyLogs.monthEntries', { count: String(monthDates.length) })}
              </span>
              {showingFallbackRecent && (
                <span className="font-normal normal-case">{t('dailyLogs.noEntriesInMonth')}</span>
              )}
            </div>
            <div className="max-h-52 divide-y divide-neutral-100 overflow-y-auto scrollbar-thin dark:divide-zinc-700/60">
              {listDates.map((date) => {
                const active = selectedDate === date;
                return (
                  <button
                    key={date}
                    type="button"
                    onClick={() => void loadLog(date)}
                    className={`flex w-full items-center justify-between px-3.5 py-2 text-left text-xs transition-colors ${
                      active
                        ? 'bg-neutral-100 font-semibold text-neutral-900 dark:bg-zinc-700/80 dark:text-white'
                        : 'text-neutral-700 hover:bg-neutral-50 dark:text-neutral-300 dark:hover:bg-zinc-700/40'
                    }`}
                  >
                    <span className="font-mono tabular-nums">{date}</span>
                    <span className="text-[11px] text-neutral-400 dark:text-neutral-400">
                      {formatRelativeLabel(date, locale, t)}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      </aside>

      {/* Right: Editorial Log Sheet */}
      <section className="lg:col-span-8">
        {selectedDate && (
          <div className="border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-800">
            <header className="flex items-center justify-between gap-3 border-b border-neutral-200 px-5 py-3.5 dark:border-zinc-700">
              <div className="min-w-0">
                <div className="flex items-baseline gap-2.5">
                  <h3 className="font-mono text-base font-semibold tracking-tight text-neutral-900 dark:text-white">
                    {selectedDate}
                  </h3>
                  <span className="text-xs text-neutral-500 dark:text-neutral-400">
                    {formatRelativeLabel(selectedDate, locale, t)}
                  </span>
                </div>
                <p className="mt-0.5 truncate text-xs text-neutral-400 dark:text-neutral-500">
                  {formatFullHeading(selectedDate, locale)}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-0.5">
                <BrutalIconButton
                  onClick={() => olderDate && void loadLog(olderDate)}
                  disabled={!olderDate}
                  label={t('dailyLogs.prevLog')}
                  className="h-7 w-7"
                >
                  <ChevronLeftIcon className="h-4 w-4" aria-hidden="true" />
                </BrutalIconButton>
                <BrutalIconButton
                  onClick={() => newerDate && void loadLog(newerDate)}
                  disabled={!newerDate}
                  label={t('dailyLogs.nextLog')}
                  className="h-7 w-7"
                >
                  <ChevronRightIcon className="h-4 w-4" aria-hidden="true" />
                </BrutalIconButton>
              </div>
            </header>

            <LogContentArea loading={loading} error={error} content={content} />
          </div>
        )}
      </section>
    </div>
  );
};
