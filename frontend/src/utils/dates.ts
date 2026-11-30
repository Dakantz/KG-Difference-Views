// Dates of result values and date constraints. The backend sends xsd:date/xsd:dateTime literals as
// their lexical form ("1879-03-14", "1879-03-14T10:00:00+01:00", "-0044-03-15"), sometimes in N3
// form ("1879-03-14"^^xsd:date). `new Date()` misreads several of these (years before 100, BC
// years, no zone means local time for date-times) and parseFloat reads "1879-03-14" as 1879, so
// they are parsed here. Dates are kept in UTC and formatted in UTC, so a date never shows as the
// previous day west of UTC.

// year (4+ digits, may be negative), month, day, time, zone; a month at least, so plain years
// ("1879", xsd:gYear) stay numbers
const XSD_DATE = /^(-?\d{4,})-(\d{2})(?:-(\d{2}))?(?:T(\d{2}):(\d{2})(?::(\d{2})(\.\d+)?)?)?(Z|[+-]\d{2}:\d{2})?$/
// a literal in N3 form: "lexical"^^datatype or "lexical"@lang
const N3_LITERAL = /^"([\s\S]*)"(?:\^\^\S+|@[\w-]+)?$/
const NUMBER = /^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/

/** The lexical form of a value (strips the quotes and datatype/language of an N3 literal). */
function lexical(value: unknown): string | null {
    if (value === null || value === undefined) {
        return null
    }
    const s = String(value).trim()
    return N3_LITERAL.exec(s)?.[1] ?? s
}

/** Whether a result value is missing (an unbound OPTIONAL variable). */
export function isMissing(value: unknown): boolean {
    return value === null || value === undefined || value === ''
}

/** A date or date-time value (Date, xsd lexical form or N3 literal) as a Date, else null. */
export function parseDate(value: unknown): Date | null {
    if (value instanceof Date) {
        return isNaN(value.getTime()) ? null : value
    }
    if (typeof value !== 'string') {
        return null
    }
    const m = XSD_DATE.exec(lexical(value) ?? '')
    if (!m) {
        return null
    }
    const [, y, mo, d, h, mi, s, frac, zone] = m
    const year = Number(y), month = Number(mo), day = d ? Number(d) : 1
    const hour = h ? Number(h) : 0, minute = mi ? Number(mi) : 0, second = s ? Number(s) : 0
    if (month < 1 || month > 12 || day < 1 || day > 31 || hour > 24 || minute > 59 || second > 60) {
        return null
    }
    const date = new Date(0)
    // setUTCFullYear: Date.UTC would read the years 0-99 as 1900-1999
    date.setUTCFullYear(year, month - 1, day)
    date.setUTCHours(hour, minute, second, frac ? Math.round(Number(frac) * 1000) : 0)
    if (date.getUTCDate() != day) {
        // e.g. 2023-02-30
        return null
    }
    // the zone of a date-time; a date keeps its calendar day (1879-03-14+02:00 is still March 14)
    if (h && zone && zone != 'Z') {
        const sign = zone[0] == '-' ? -1 : 1
        const offset_min = Number(zone.slice(1, 3)) * 60 + Number(zone.slice(4, 6))
        date.setTime(date.getTime() - sign * offset_min * 60_000)
    }
    return date
}

/** The timestamp of a date value; numbers are taken as timestamps already. NaN if it is none. */
export function dateTime(value: unknown): number {
    if (typeof value === 'number') {
        return value
    }
    return parseDate(value)?.getTime() ?? NaN
}

/** A number value (number, or a string that is entirely a number), else null. */
export function parseNumber(value: unknown): number | null {
    if (typeof value === 'number') {
        return Number.isFinite(value) ? value : null
    }
    const s = lexical(value)
    return s !== null && NUMBER.test(s) ? Number(s) : null
}

/** A date (Date or timestamp) for display, in UTC; with the time if ``with_time``. */
export function formatDate(value: Date | number, with_time = false): string {
    const date = typeof value === 'number' ? new Date(value) : value
    if (isNaN(date.getTime())) {
        return ''
    }
    const options: Intl.DateTimeFormatOptions = { timeZone: 'UTC', year: 'numeric', month: 'short', day: 'numeric' }
    if (with_time) {
        Object.assign(options, { hour: '2-digit', minute: '2-digit' })
    }
    const text = date.toLocaleString(undefined, options)
    // BC years: toLocaleString shows them as positive years
    return date.getUTCFullYear() <= 0 && !/BC|v\. Chr/.test(text) ? `${text} BC` : text
}

/** The calendar date of a Date in xsd:date form (UTC, years padded to 4 digits). */
export function toXsdDate(date: Date): string {
    const y = date.getUTCFullYear()
    const year = `${y < 0 ? '-' : ''}${String(Math.abs(y)).padStart(4, '0')}`
    return `${year}-${String(date.getUTCMonth() + 1).padStart(2, '0')}-${String(date.getUTCDate()).padStart(2, '0')}`
}
