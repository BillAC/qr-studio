/**
 * Notification helpers for Cloudflare Worker:
 *  1. Resend HTTPS API (cloud-resilient, delivers to any tag owner email even if home is offline)
 *  2. Home Assistant Webhook (optional best-effort push to Pixel 10 Pro when home is online)
 */

import { escapeHtml } from "./template.js";

const BOT_UA_PATTERN =
  /(bot|crawler|spider|slurp|facebookexternalhit|whatsapp|telegrambot|slackbot|discordbot|twitterbot|linkedinbot|applebot|preview|curl|wget|python-requests|go-http-client|headlesschrome|lighthouse|uptimerobot|uptime-kuma)/i;

export function isLikelyBot(userAgent) {
  if (!userAgent || !userAgent.trim()) return true;
  return BOT_UA_PATTERN.test(userAgent);
}

export function summarizeUserAgent(userAgent) {
  if (!userAgent) return "Unknown";
  if (/iPhone/i.test(userAgent)) return "iPhone";
  if (/iPad/i.test(userAgent)) return "iPad";
  if (/Android/i.test(userAgent)) return "Android";
  if (/Macintosh|Mac OS X/i.test(userAgent)) return "macOS";
  if (/Windows/i.test(userAgent)) return "Windows";
  if (/Linux/i.test(userAgent)) return "Linux";
  return userAgent.slice(0, 60);
}

export function formatLocation(event) {
  const parts = [event.city, event.region, event.country].filter(Boolean);
  return parts.length ? parts.join(", ") : "Unknown location";
}

export function buildMapUrl(lat, lng) {
  if (typeof lat !== "number" || typeof lng !== "number") return null;
  if (!Number.isFinite(lat) || !Number.isFinite(lng)) return null;
  return `https://maps.google.com/?q=${lat.toFixed(6)},${lng.toFixed(6)}`;
}

export async function sendResendEmail(env, tag, event, fetchImpl = fetch) {
  if (!env.RESEND_API_KEY || !tag.email) {
    return { sent: false, reason: "resend_not_configured" };
  }

  const isMessage = event.type === "message";
  const itemName = tag.label || `${tag.owner_name || "Lost"}'s Tag`;
  const loc = formatLocation(event);
  const mapUrl = buildMapUrl(event.lat, event.lng);

  const subject = isMessage
    ? `[LOST ITEM MESSAGE] ${itemName} (${tag.slug})`
    : `[TAG SCANNED] ${itemName} was just scanned (${loc})`;

  const lines = [
    isMessage
      ? `Someone sent a message about your tag "${itemName}" (${tag.slug}).`
      : `Your lost-item QR tag "${itemName}" (${tag.slug}) was just scanned.`,
    `Time (UTC): ${event.ts}`,
    `Approx. IP Location: ${loc}`,
    `Device: ${event.ua_summary || "Unknown"}`,
  ];

  if (isMessage) {
    if (event.finder_name) lines.push(`Finder Name: ${event.finder_name}`);
    if (event.finder_contact) lines.push(`Finder Contact: ${event.finder_contact}`);
    lines.push(`Message:\n${event.message || ""}`);
  }
  if (mapUrl) {
    lines.push(`Shared GPS Location: ${mapUrl}${event.accuracy ? ` (±${event.accuracy}m)` : ""}`);
  }

  const htmlParts = [
    `<h2 style="margin:0 0 12px;color:#0f172a;">${escapeHtml(
      isMessage ? `New Finder Message: ${itemName}` : `QR Tag Scanned: ${itemName}`
    )}</h2>`,
    `<p style="margin:0 0 8px;"><strong>Tag:</strong> ${escapeHtml(itemName)} (<code>${escapeHtml(tag.slug)}</code>)</p>`,
    `<p style="margin:0 0 8px;"><strong>Time (UTC):</strong> ${escapeHtml(event.ts)}</p>`,
    `<p style="margin:0 0 8px;"><strong>Approx. Location:</strong> ${escapeHtml(loc)} · <strong>Device:</strong> ${escapeHtml(event.ua_summary || "Unknown")}</p>`,
  ];

  if (isMessage) {
    htmlParts.push(
      `<div style="margin:14px 0;padding:14px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;">`,
      event.finder_name ? `<p style="margin:0 0 6px;"><strong>From:</strong> ${escapeHtml(event.finder_name)}</p>` : "",
      event.finder_contact ? `<p style="margin:0 0 6px;"><strong>Reply Contact:</strong> ${escapeHtml(event.finder_contact)}</p>` : "",
      `<p style="margin:8px 0 0;white-space:pre-wrap;">${escapeHtml(event.message || "")}</p>`,
      `</div>`
    );
  }

  if (mapUrl) {
    htmlParts.push(
      `<p style="margin:12px 0;"><a href="${escapeHtml(mapUrl)}" style="display:inline-block;padding:10px 16px;background:#2563eb;color:#fff;text-decoration:none;border-radius:8px;font-weight:600;">📍 Open Shared GPS Location in Google Maps</a>${
        event.accuracy ? ` <span style="color:#64748b;font-size:0.85em;">(±${escapeHtml(event.accuracy)}m)</span>` : ""
      }</p>`
    );
  }

  const payload = {
    from: env.ALERT_FROM_EMAIL || "Lost & Found Tags <tags@example.com>",
    to: [tag.email],
    subject,
    text: lines.join("\n"),
    html: `<div style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;max-width:520px;color:#0f172a;">${htmlParts.join("")}</div>`,
  };

  if (env.ADMIN_BCC_EMAIL && env.ADMIN_BCC_EMAIL.toLowerCase() !== tag.email.toLowerCase()) {
    payload.bcc = [env.ADMIN_BCC_EMAIL];
  }

  const resp = await fetchImpl("https://api.resend.com/emails", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.RESEND_API_KEY}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  return { sent: resp.ok, status: resp.status };
}

export async function sendHaWebhook(env, tag, event, fetchImpl = fetch) {
  if (!env.HA_WEBHOOK_URL) {
    return { sent: false, reason: "ha_webhook_not_configured" };
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 4000);
  try {
    const headers = { "Content-Type": "application/json" };
    if (env.HA_WEBHOOK_SECRET) {
      headers["X-Tag-Webhook-Secret"] = env.HA_WEBHOOK_SECRET;
    }

    const resp = await fetchImpl(env.HA_WEBHOOK_URL, {
      method: "POST",
      headers,
      signal: controller.signal,
      body: JSON.stringify({
        event_type: event.type,
        slug: tag.slug,
        label: tag.label || tag.owner_name,
        owner_name: tag.owner_name,
        status: tag.status,
        ts: event.ts,
        location: formatLocation(event),
        ua_summary: event.ua_summary,
        finder_name: event.finder_name || null,
        finder_contact: event.finder_contact || null,
        message: event.message || null,
        map_url: buildMapUrl(event.lat, event.lng),
      }),
    });
    return { sent: resp.ok, status: resp.status };
  } catch {
    // Best-effort: never fail if home internet/power is down
    return { sent: false, reason: "ha_unreachable" };
  } finally {
    clearTimeout(timer);
  }
}

export async function dispatchAlerts(env, tag, event, fetchImpl = fetch) {
  const results = await Promise.allSettled([
    sendResendEmail(env, tag, event, fetchImpl),
    sendHaWebhook(env, tag, event, fetchImpl),
  ]);
  return {
    resend: results[0].status === "fulfilled" ? results[0].value : { sent: false, reason: "error" },
    ha: results[1].status === "fulfilled" ? results[1].value : { sent: false, reason: "error" },
  };
}
