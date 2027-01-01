#!/usr/bin/env node
/* Release guard: refuse to bundle an APK pointed at a temporary or local API.
 * EXPO_PUBLIC_BACKEND_URL is inlined into the JS bundle at build time, so a bad value
 * ships a broken app ("Network request failed"). Usage: node scripts/check-backend-url.js */
const fs = require("fs");
const path = require("path");
let url = process.env.EXPO_PUBLIC_BACKEND_URL;
if (!url) {
  const envFile = path.join(__dirname, "..", ".env");
  if (fs.existsSync(envFile)) {
    const m = fs.readFileSync(envFile, "utf8").match(/^EXPO_PUBLIC_BACKEND_URL=(.*)$/m);
    if (m) url = m[1].trim().replace(/^['"]|['"]$/g, "");
  }
}
const bad = (msg) => { console.error(`✖ EXPO_PUBLIC_BACKEND_URL ${msg}`); process.exit(1); };
if (!url) bad("is not set");
if (!/^https:\/\//.test(url)) bad(`must be https:// (got ${url})`);
if (/trycloudflare\.com|ngrok|localhost|127\.0\.0\.1|10\.0\.2\.2|192\.168\./i.test(url)) bad(`points at a temporary/local host (${url})`);
if (/\/$/.test(url)) bad("must not end with /");
console.log(`✔ Release API: ${url}`);
