// Download the published Android build into public/downloads before a Render web build.
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");
const { Readable } = require("stream");
const { pipeline } = require("stream/promises");

const NAME = "CleanOps-1.2.2.apk";
const SIZE = 86685918;
const SHA256 = "747fa5730478554edfc6b156c01d000e0db6be3362bfa3b7fb028fbc17d1d779";
const SOURCES = [
  "https://cleanops-api-7e27.onrender.com/api/downloads/" + NAME,
  "https://cleanops-web.onrender.com/downloads/" + NAME,
];
const dir = path.join(__dirname, "..", "public", "downloads");
const dest = path.join(dir, NAME);

function valid(file) {
  if (!fs.existsSync(file) || fs.statSync(file).size !== SIZE) return false;
  return crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex") === SHA256;
}

async function main() {
  if (!process.env.RENDER && !process.argv.includes("--force")) return;
  if (valid(dest)) return;
  fs.mkdirSync(dir, { recursive: true });
  const tmp = dest + ".part";
  for (const url of SOURCES) {
    for (let attempt = 1; attempt <= 2; attempt++) {
      try {
        const res = await fetch(url, { headers: { "Accept-Encoding": "identity" }, signal: AbortSignal.timeout(180000) });
        if (!res.ok || !res.body) throw new Error("HTTP " + res.status);
        await pipeline(Readable.fromWeb(res.body), fs.createWriteStream(tmp));
        if (!valid(tmp)) throw new Error("Size or SHA-256 mismatch");
        fs.renameSync(tmp, dest);
        console.log("APK downloaded and verified:", NAME);
        return;
      } catch (e) {
        fs.rmSync(tmp, { force: true });
        console.error("APK download failed from", url, "attempt", attempt, ":", e.message);
      }
    }
  }
  throw new Error("Unable to download verified APK " + NAME);
}
main().catch((e) => { console.error(e.message); process.exit(1); });
