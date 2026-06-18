const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function parseBody(req) {
  if (!req.body) return {};
  if (typeof req.body === "object") return req.body;
  try {
    return JSON.parse(req.body);
  } catch {
    return {};
  }
}

function send(res, statusCode, payload) {
  res.statusCode = statusCode;
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  res.end(JSON.stringify(payload));
}

function leadText(lead) {
  return [
    "New THELMA Pro access request",
    "",
    `Email: ${lead.email}`,
    `Name: ${lead.name || "n/a"}`,
    `Feature: ${lead.feature || "THELMA Pro"}`,
    `Use case: ${lead.useCase || "n/a"}`,
    `Page: ${lead.path || "n/a"}`,
    `Source: ${lead.source || "n/a"}`,
    `Created: ${lead.createdAt}`,
  ].join("\n");
}

async function sendViaResend(lead) {
  const apiKey = process.env.RESEND_API_KEY;
  if (!apiKey) return false;
  const from = process.env.PRO_ACCESS_EMAIL_FROM || "THELMA <pro@gestionvelora.com>";
  const response = await fetch("https://api.resend.com/emails", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${apiKey}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      from,
      to: [lead.to],
      reply_to: lead.email,
      subject: `THELMA Pro access request - ${lead.feature || "THELMA Pro"}`,
      text: leadText(lead),
    }),
  });
  if (!response.ok) throw new Error(`Resend failed: ${response.status}`);
  return true;
}

module.exports = async function proAccess(req, res) {
  if (req.method === "OPTIONS") {
    res.setHeader("Access-Control-Allow-Methods", "POST, OPTIONS");
    res.setHeader("Access-Control-Allow-Headers", "Content-Type");
    return send(res, 204, {});
  }

  if (req.method !== "POST") {
    res.setHeader("Allow", "POST, OPTIONS");
    return send(res, 405, { error: "Method not allowed" });
  }

  const body = parseBody(req);
  const email = String(body.email || "").trim().toLowerCase();
  if (!emailPattern.test(email)) {
    return send(res, 400, { error: "Valid work email required" });
  }

  const lead = {
    to: process.env.PRO_ACCESS_EMAIL_TO || "info@gestionvelora.com",
    email,
    name: String(body.name || "").trim().slice(0, 120),
    feature: String(body.feature || "THELMA Pro").trim().slice(0, 160),
    useCase: String(body.useCase || "").trim().slice(0, 1200),
    path: String(body.path || "").trim().slice(0, 300),
    source: String(body.source || "public-paywall").trim().slice(0, 80),
    createdAt: new Date().toISOString(),
  };

  try {
    if (await sendViaResend(lead)) {
      return send(res, 202, { ok: true, channel: "email" });
    }
  } catch (error) {
    return send(res, 502, { error: "Email send failed" });
  }

  const webhookUrl = process.env.PRO_ACCESS_WEBHOOK_URL;
  if (!webhookUrl) {
    return send(res, 503, {
      error: "Pro access intake is not configured",
      lead,
    });
  }

  const response = await fetch(webhookUrl, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(lead),
  });

  if (!response.ok) {
    return send(res, 502, { error: "Webhook failed" });
  }

  return send(res, 202, { ok: true });
};
