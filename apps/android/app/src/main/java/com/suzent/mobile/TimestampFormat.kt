package com.suzent.mobile

import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.util.Locale

/**
 * Same day → time; same year → abbreviated month, day and time; otherwise a short date.
 * [bestPattern] maps a skeleton such as "MMMdhm" to the locale's pattern
 * (`DateFormat.getBestDateTimePattern` on device).
 */
fun formatTimestamp(raw: String, now: ZonedDateTime, locale: Locale, is24Hour: Boolean,
                    bestPattern: (String) -> String): String = runCatching {
    val time = OffsetDateTime.parse(raw).atZoneSameInstant(now.zone)
    val clock = if (is24Hour) "Hm" else "hm"
    val formatter = when {
        time.toLocalDate() == now.toLocalDate() -> DateTimeFormatter.ofPattern(bestPattern(clock), locale)
        time.year == now.year -> DateTimeFormatter.ofPattern(bestPattern("MMMd$clock"), locale)
        else -> DateTimeFormatter.ofLocalizedDate(FormatStyle.SHORT).withLocale(locale)
    }
    time.format(formatter)
}.getOrDefault(raw)

/** The local calendar day an ISO time falls on, or null when it cannot be read. */
fun localDay(raw: String?, zone: ZoneId): LocalDate? =
    raw?.let { runCatching { OffsetDateTime.parse(it).atZoneSameInstant(zone).toLocalDate() }.getOrNull() }

/** Just the clock time, for rows already sitting under their day's heading. */
fun clockTime(raw: String, zone: ZoneId, locale: Locale, is24Hour: Boolean, bestPattern: (String) -> String): String = runCatching {
    OffsetDateTime.parse(raw).atZoneSameInstant(zone).format(DateTimeFormatter.ofPattern(bestPattern(if (is24Hour) "Hm" else "hm"), locale))
}.getOrDefault(raw)

/** A day heading: today and yesterday by name, other days as date and weekday, with the year once it differs. */
fun dayHeading(day: LocalDate, today: LocalDate, locale: Locale, todayLabel: String, yesterdayLabel: String,
               bestPattern: (String) -> String): String = when (day) {
    today -> todayLabel
    today.minusDays(1) -> yesterdayLabel
    else -> {
        val date = day.format(DateTimeFormatter.ofPattern(bestPattern(if (day.year == today.year) "MMMd" else "yMMMd"), locale))
        "$date · ${day.format(DateTimeFormatter.ofPattern("EEE", locale))}"
    }
}

/**
 * A chat's time as a messaging app shows it: the clock today, then yesterday, the weekday within the week,
 * the date this year, and a short date before that.
 */
fun chatListStamp(raw: String, now: ZonedDateTime, locale: Locale, is24Hour: Boolean, yesterdayLabel: String,
                  bestPattern: (String) -> String): String = runCatching {
    val time = OffsetDateTime.parse(raw).atZoneSameInstant(now.zone)
    val days = java.time.temporal.ChronoUnit.DAYS.between(time.toLocalDate(), now.toLocalDate())
    when {
        days <= 0L -> time.format(DateTimeFormatter.ofPattern(bestPattern(if (is24Hour) "Hm" else "hm"), locale))
        days == 1L -> yesterdayLabel
        days < 7L -> time.format(DateTimeFormatter.ofPattern("EEE", locale))
        time.year == now.year -> time.format(DateTimeFormatter.ofPattern(bestPattern("MMMd"), locale))
        else -> time.format(DateTimeFormatter.ofLocalizedDate(FormatStyle.SHORT).withLocale(locale))
    }
}.getOrDefault(raw)
