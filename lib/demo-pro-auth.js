const crypto = require("node:crypto");

const DEFAULT_SESSION_HOURS = 12;

function parseBody(req) {
  if (!req.body) return {};
  if (typeof req.body === "object") return req.body;
  try {
    return JSON.parse(req.body);
  } catch {
    return {};
  }
}

function sendJson(res, statusCode, payload) {
  res.statusCode = statusCode;
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  res.setHeader("Cache-Control", "no-store, max-age=0");
  res.end(JSON.stringify(payload));
}

function base64url(value) {
  return Buffer.from(value).toString("base64url");
}

function decodeBase64url(value) {
  return Buffer.from(value, "base64url").toString("utf8");
}

function secret() {
  return process.env.THELMA_DEMO_AUTH_SECRET?.trim() || "";
}

function sha256Hex(value) {
  return crypto.createHash("sha256").update(value).digest("hex");
}

function timingSafeEqualText(a, b) {
  const left = Buffer.from(String(a));
  const right = Buffer.from(String(b));
  if (left.length !== right.length) return false;
  return crypto.timingSafeEqual(left, right);
}

function demoEmail() {
  return String(process.env.THELMA_DEMO_EMAIL || "").trim().toLowerCase();
}

function demoPasswordHash() {
  return String(process.env.THELMA_DEMO_PASSWORD_SHA256 || "").trim().toLowerCase();
}

function demoAuthConfigured() {
  return Boolean(demoEmail() && /^[a-f0-9]{64}$/.test(demoPasswordHash()) && secret());
}

function validDemoCredentials(email, password) {
  if (!demoAuthConfigured()) return false;
  const normalizedEmail = String(email || "").trim().toLowerCase();
  const passwordHash = sha256Hex(String(password || ""));
  return (
    timingSafeEqualText(normalizedEmail, demoEmail()) &&
    timingSafeEqualText(passwordHash, demoPasswordHash())
  );
}

function sign(body) {
  return crypto.createHmac("sha256", secret()).update(body).digest("base64url");
}

function issueDemoToken(email) {
  if (!demoAuthConfigured()) throw new Error("Demo authentication is not configured");
  const now = Math.floor(Date.now() / 1000);
  const ttlSeconds = Number(process.env.THELMA_DEMO_SESSION_HOURS || DEFAULT_SESSION_HOURS) * 3600;
  const payload = {
    sub: String(email || demoEmail()).trim().toLowerCase(),
    tier: "pro",
    iat: now,
    exp: now + Math.max(3600, ttlSeconds),
  };
  const body = base64url(JSON.stringify(payload));
  return `${body}.${sign(body)}`;
}

function verifyDemoToken(token) {
  if (!demoAuthConfigured()) return null;
  const raw = String(token || "").trim();
  const [body, signature] = raw.split(".");
  if (!body || !signature || !timingSafeEqualText(signature, sign(body))) return null;
  let payload = null;
  try {
    payload = JSON.parse(decodeBase64url(body));
  } catch {
    return null;
  }
  const now = Math.floor(Date.now() / 1000);
  if (payload?.tier !== "pro" || Number(payload.exp || 0) <= now) return null;
  return payload;
}

function bearerToken(req) {
  const header = req.headers?.authorization || req.headers?.Authorization || "";
  const match = String(header).match(/^Bearer\s+(.+)$/i);
  return match ? match[1] : "";
}

module.exports = {
  bearerToken,
  demoAuthConfigured,
  demoEmail,
  issueDemoToken,
  parseBody,
  sendJson,
  validDemoCredentials,
  verifyDemoToken,
};
