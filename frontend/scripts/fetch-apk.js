// Download the published Android builds into public/downloads before a Render web build.
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");
const { Readable } = require("stream");
const { pipeline } = require("stream/promises");

const BUILDS = [
  { NAME: "CleanOps-1.2.2.apk", SIZE: 86685918, SHA256: "747fa5730478554edfc6b156c01d000e0db6be3362bfa3b7fb028fbc17d1d779" },
  { NAME: "CleanOps-1.2.3.apk", SIZE: 86697862, SHA256: "2cf74a86956214658be12cba8b0226e40ef1eeaf6691a615779e609803a83f79" },
  { NAME: "CleanOps-1.2.4.apk", SIZE: 86714954, SHA256: "70681ac64885899dcde7760ad11101a493fe7df32f5b690848f4f2f9182bdedd" },
];
const dir = path.join(__dirname, "..", "public", "downloads");

function valid(file, b) {
  if (!fs.existsSync(file) || fs.statSync(file).size !== b.SIZE) return false;
  return crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex") === b.SHA256;
}

async function fetchBuild(b) {
  const dest = path.join(dir, b.NAME);
  if (valid(dest, b)) return;
  fs.mkdirSync(dir, { recursive: true });
  const tmp = dest + ".part";
  const sources = [
    "https://cleanops-api-7e27.onrender.com/api/downloads/" + b.NAME,
    "https://cleanops-web.onrender.com/downloads/" + b.NAME,
  ];
  for (const url of sources) {
    for (let attempt = 1; attempt <= 2; attempt++) {
      try {
        const res = await fetch(url, { headers: { "Accept-Encoding": "identity" }, signal: AbortSignal.timeout(180000) });
        if (!res.ok || !res.body) throw new Error("HTTP " + res.status);
        await pipeline(Readable.fromWeb(res.body), fs.createWriteStream(tmp));
        if (!valid(tmp, b)) throw new Error("Size or SHA-256 mismatch");
        fs.renameSync(tmp, dest);
        console.log("APK downloaded and verified:", b.NAME);
        return;
      } catch (e) {
        fs.rmSync(tmp, { force: true });
        console.error("APK download failed from", url, "attempt", attempt, ":", e.message);
      }
    }
  }
  throw new Error("Unable to download verified APK " + b.NAME);
}

async function main() {
  if (!process.env.RENDER && !process.argv.includes("--force")) return;
  for (const b of BUILDS) await fetchBuild(b);
}
main().catch((e) => { console.error(e.message); process.exit(1); });
