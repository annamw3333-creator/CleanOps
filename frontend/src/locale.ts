// Country / locale helpers for English-speaking markets.
export type CountryCode = "US" | "CA" | "GB" | "AU" | "NZ" | "IE";

export type Locale = {
  country: CountryCode;
  country_name: string;
  timezone: string;
  currency: string;
  currency_symbol: string;
  dial_code: string;
  region_label: string;
  postal_label: string;
  postal_example: string;
  date_format: string;
  hour_cycle: 12 | 24;
  tax_label: string;
  week_start: string;
};

export const COUNTRY_NAMES: Record<CountryCode, string> = {
  US: "United States", CA: "Canada", GB: "United Kingdom", AU: "Australia", NZ: "New Zealand", IE: "Ireland",
};

const CA_TZ = ["America/St_Johns", "America/Halifax", "America/Toronto", "America/Montreal", "America/Winnipeg",
  "America/Regina", "America/Edmonton", "America/Vancouver", "America/Whitehorse", "America/Yellowknife",
  "America/Iqaluit", "America/Moncton"];

export function browserTimezone(): string {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch { return ""; }
}

export function browserLocale(): string {
  try {
    if (typeof navigator !== "undefined" && navigator.language) return navigator.language;
    return Intl.DateTimeFormat().resolvedOptions().locale || "";
  } catch { return ""; }
}

export function guessCountry(): CountryCode {
  const loc = browserLocale();
  const m = /[-_]([A-Za-z]{2})$/.exec(loc);
  const region = m ? m[1].toUpperCase() : "";
  const alias: Record<string, CountryCode> = { UK: "GB" };
  const r = (alias[region] || region) as CountryCode;
  if (COUNTRY_NAMES[r]) return r;
  const tz = browserTimezone();
  if (tz === "Europe/London") return "GB";
  if (tz === "Europe/Dublin") return "IE";
  if (tz.startsWith("Australia/")) return "AU";
  if (tz.startsWith("Pacific/Auckland") || tz.startsWith("Pacific/Chatham")) return "NZ";
  if (CA_TZ.includes(tz)) return "CA";
  if (tz.startsWith("America/") || tz === "Pacific/Honolulu") return "US";
  return "CA";
}

const DEFAULTS: Record<CountryCode, Locale> = {
  US: { country: "US", country_name: "United States", timezone: "America/New_York", currency: "USD", currency_symbol: "$", dial_code: "1", region_label: "State", postal_label: "ZIP code", postal_example: "90210", date_format: "MM/DD/YYYY", hour_cycle: 12, tax_label: "Sales tax", week_start: "sunday" },
  CA: { country: "CA", country_name: "Canada", timezone: "America/Regina", currency: "CAD", currency_symbol: "$", dial_code: "1", region_label: "Province", postal_label: "Postal code", postal_example: "T2P 1J9", date_format: "DD/MM/YYYY", hour_cycle: 12, tax_label: "GST/HST/PST", week_start: "monday" },
  GB: { country: "GB", country_name: "United Kingdom", timezone: "Europe/London", currency: "GBP", currency_symbol: "£", dial_code: "44", region_label: "Country", postal_label: "Postcode", postal_example: "SW1A 1AA", date_format: "DD/MM/YYYY", hour_cycle: 24, tax_label: "VAT", week_start: "monday" },
  AU: { country: "AU", country_name: "Australia", timezone: "Australia/Sydney", currency: "AUD", currency_symbol: "$", dial_code: "61", region_label: "State", postal_label: "Postcode", postal_example: "2000", date_format: "DD/MM/YYYY", hour_cycle: 12, tax_label: "GST", week_start: "monday" },
  NZ: { country: "NZ", country_name: "New Zealand", timezone: "Pacific/Auckland", currency: "NZD", currency_symbol: "$", dial_code: "64", region_label: "Region", postal_label: "Postcode", postal_example: "6011", date_format: "DD/MM/YYYY", hour_cycle: 12, tax_label: "GST", week_start: "monday" },
  IE: { country: "IE", country_name: "Ireland", timezone: "Europe/Dublin", currency: "EUR", currency_symbol: "€", dial_code: "353", region_label: "County", postal_label: "Eircode", postal_example: "D02 X285", date_format: "DD/MM/YYYY", hour_cycle: 24, tax_label: "VAT", week_start: "monday" },
};

export function defaultLocale(country: CountryCode): Locale {
  const d = { ...DEFAULTS[country] };
  const tz = browserTimezone();
  if (tz && guessCountry() === country) d.timezone = tz;
  return d;
}

export function localeOf(user: any): Locale {
  const l = user?.locale;
  if (l && DEFAULTS[l.country as CountryCode]) return { ...DEFAULTS[l.country as CountryCode], ...l };
  return DEFAULTS.CA;
}

/** Money with the company's currency. Dollar currencies show the code to avoid ambiguity. */
export function money(amount: number | string, locale: Locale, opts: { decimals?: boolean } = {}): string {
  const n = Number(amount) || 0;
  const whole = Number.isInteger(n) && !opts.decimals;
  const num = n.toLocaleString("en-US", { minimumFractionDigits: whole ? 0 : 2, maximumFractionDigits: 2 });
  const sym = locale.currency_symbol;
  const code = ["USD", "CAD", "AUD", "NZD"].includes(locale.currency) ? " " + locale.currency : "";
  return sym + num + code;
}

/** Plan price text: symbol plus code for dollar currencies, e.g. "$29.99 CAD", "£29.99", "€29.99". */
export function planPrice(amount: number, locale: Locale): string {
  return money(amount, locale, { decimals: !Number.isInteger(amount) });
}

export function formatDate(iso: string | undefined | null, locale: Locale): string {
  if (!iso) return "";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso));
  if (!m) return String(iso);
  return locale.date_format === "MM/DD/YYYY" ? m[2] + "/" + m[3] + "/" + m[1] : m[3] + "/" + m[2] + "/" + m[1];
}

/** Parse a typed local date (MM/DD/YYYY or DD/MM/YYYY, or ISO) into YYYY-MM-DD. */
export function parseDate(input: string, locale: Locale): string | null {
  const s = (input || "").trim();
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s;
  const m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(s);
  if (!m) return null;
  const [mm, dd] = locale.date_format === "MM/DD/YYYY" ? [m[1], m[2]] : [m[2], m[1]];
  const mi = Number(mm), di = Number(dd);
  if (mi < 1 || mi > 12 || di < 1 || di > 31) return null;
  return m[3] + "-" + String(mi).padStart(2, "0") + "-" + String(di).padStart(2, "0");
}

export function formatTime(hhmm: string | undefined | null, locale: Locale): string {
  if (!hhmm) return "";
  const m = /^(\d{1,2}):(\d{2})/.exec(hhmm);
  if (!m) return hhmm;
  const h = Number(m[1]);
  if (locale.hour_cycle === 24) return String(h).padStart(2, "0") + ":" + m[2];
  const suffix = h >= 12 ? "PM" : "AM";
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return h12 + ":" + m[2] + " " + suffix;
}

const POSTAL: Record<CountryCode, RegExp> = {
  US: /^\d{5}(-\d{4})?$/,
  CA: /^[ABCEGHJ-NPRSTVXY]\d[ABCEGHJ-NPRSTV-Z][ ]?\d[ABCEGHJ-NPRSTV-Z]\d$/i,
  GB: /^(GIR ?0AA|[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2})$/i,
  AU: /^\d{4}$/,
  NZ: /^\d{4}$/,
  IE: /^(?:D6W|[AC-FHKNPRTV-Y]\d{2}) ?[0-9AC-FHKNPRTV-Y]{4}$/i,
};

export function validPostal(value: string, country: CountryCode): boolean {
  if (!value || !value.trim()) return true;
  return POSTAL[country].test(value.trim());
}

const DIAL: Record<CountryCode, string> = { US: "1", CA: "1", GB: "44", AU: "61", NZ: "64", IE: "353" };

export function toE164(phone: string, country: CountryCode): string {
  const raw = (phone || "").trim();
  let digits = raw.replace(/\D/g, "");
  if (!digits) return "";
  if (raw.startsWith("+")) return "+" + digits;
  if (digits.startsWith("00")) return "+" + digits.slice(2);
  const dial = DIAL[country];
  if (dial === "1") return digits.length === 11 && digits.startsWith("1") ? "+" + digits : "+1" + digits;
  if (digits.startsWith("0")) digits = digits.replace(/^0+/, "");
  else if (digits.startsWith(dial) && digits.length > dial.length + 6) return "+" + digits;
  return "+" + dial + digits;
}

/** Local display formatting while typing. */
export function formatPhoneLocal(phone: string, country: CountryCode): string {
  const raw = phone || "";
  if (raw.trim().startsWith("+")) return raw;
  const d = raw.replace(/\D/g, "");
  if (country === "US" || country === "CA") {
    const n = d.length === 11 && d.startsWith("1") ? d.slice(1) : d;
    if (n.length <= 3) return n;
    if (n.length <= 6) return "(" + n.slice(0, 3) + ") " + n.slice(3);
    return "(" + n.slice(0, 3) + ") " + n.slice(3, 6) + "-" + n.slice(6, 10);
  }
  if (country === "GB") {
    if (d.length <= 5) return d;
    return d.slice(0, 5) + " " + d.slice(5, 11);
  }
  if (country === "AU") {
    if (d.startsWith("04")) return [d.slice(0, 4), d.slice(4, 7), d.slice(7, 10)].filter(Boolean).join(" ");
    return [d.slice(0, 2), d.slice(2, 6), d.slice(6, 10)].filter(Boolean).join(" ");
  }
  if (d.length <= 3) return d;
  if (d.length <= 6) return d.slice(0, 3) + " " + d.slice(3);
  return d.slice(0, 3) + " " + d.slice(3, 6) + " " + d.slice(6, 11);
}
