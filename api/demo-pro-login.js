const {
  demoAuthConfigured,
  demoEmail,
  issueDemoToken,
  parseBody,
  sendJson,
  validDemoCredentials,
} = require("../lib/demo-pro-auth");

module.exports = async function demoProLogin(req, res) {
  if (req.method === "OPTIONS") {
    res.setHeader("Access-Control-Allow-Methods", "POST, OPTIONS");
    res.setHeader("Access-Control-Allow-Headers", "Content-Type");
    return sendJson(res, 204, {});
  }

  if (req.method !== "POST") {
    res.setHeader("Allow", "POST, OPTIONS");
    return sendJson(res, 405, { error: "Method not allowed" });
  }

  if (!demoAuthConfigured()) {
    return sendJson(res, 503, { error: "Pro demo login is unavailable." });
  }

  const body = parseBody(req);
  const email = String(body.email || "").trim().toLowerCase();
  const password = String(body.password || "");
  if (!validDemoCredentials(email, password)) {
    return sendJson(res, 401, { error: "Email or password did not match a Pro account." });
  }

  const token = issueDemoToken(email || demoEmail());
  return sendJson(res, 200, {
    ok: true,
    email: email || demoEmail(),
    tier: "pro",
    token,
  });
};
