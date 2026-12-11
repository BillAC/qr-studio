/**
 * Cloudflare Worker for public lost-item QR tags (e.g. https://tag.example.com)
 *
 * Routes:
 *   GET  /robots.txt              -> Disallow all crawlers
 *   GET  /health                  -> Lightweight status check
 *   GET  /                        -> Neutral landing page (no tag listing)
 *   GET  /legacy/<filename>       -> Redirects legacy static HTML tag links to their new random slug
 *   GET  /<slug>                  -> Renders lost-item HTML card + async scan logging/alerting
 *   POST /<slug>/message          -> Receives finder message + optional GPS + immediate alert
 */

import { renderLandingPage, renderMessagePage, renderTagPage } from "./template.js";
import { dispatchAlerts, isLikelyBot, summarizeUserAgent } from "./notify.js";

const SECURITY_HEADERS = {
  "X-Robots-Tag": "noindex, nofollow, noarchive",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=(self)",
  "Content-Security-Policy":
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
};

const SLUG_RE = /^[a-z0-9]{4,24}$/i;

function htmlResponse(html, status = 200) {
  return new Response(html, {
    status,
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
      ...SECURITY_HEADERS,
    },
  });
}

function jsonResponse(obj, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      ...SECURITY_HEADERS,
    },
  });
}

async function appendScanEvent(env, slug, event) {
  const maxEntries = Math.max(5, parseInt(env.MAX_SCAN_LOG_ENTRIES || "25", 10) || 25);
  const key = `scans:${slug}`;
  let list = [];
  try {
    const existing = await env.TAGS_KV.get(key, "json");
    if (Array.isArray(existing)) list = existing;
  } catch {
    list = [];
  }
  list.unshift(event);
  if (list.length > maxEntries) list = list.slice(0, maxEntries);
  await env.TAGS_KV.put(key, JSON.stringify(list));
}

function buildBaseEvent(request, type) {
  const cf = request.cf || {};
  const ua = request.headers.get("User-Agent") || "";
  return {
    type,
    ts: new Date().toISOString(),
    country: cf.country || null,
    region: cf.region || null,
    city: cf.city || null,
    ua_summary: summarizeUserAgent(ua),
  };
}

async function handleScanRecordAndAlert(env, tag, request, fetchImpl) {
  const ua = request.headers.get("User-Agent") || "";
  if (isLikelyBot(ua)) return;

  const event = buildBaseEvent(request, "scan");
  await appendScanEvent(env, tag.slug, event);

  if (!tag.notify_on_scan) return;

  const cooldownSec = Math.max(60, parseInt(env.SCAN_ALERT_COOLDOWN_SEC || "900", 10) || 900);
  const cdKey = `alert_cd:${tag.slug}`;
  const inCooldown = await env.TAGS_KV.get(cdKey);
  if (inCooldown) return;

  await env.TAGS_KV.put(cdKey, "1", { expirationTtl: cooldownSec });
  await dispatchAlerts(env, tag, event, fetchImpl);
}

async function handleFinderMessage(env, slug, request, ctx, fetchImpl) {
  const tag = await env.TAGS_KV.get(`tag:${slug}`, "json");
  if (!tag || tag.status === "paused") {
    return jsonResponse({ error: "This tag is not active." }, 404);
  }

  let body;
  try {
    const contentType = request.headers.get("Content-Type") || "";
    if (contentType.includes("application/json")) {
      body = await request.json();
    } else {
      const formData = await request.formData();
      body = Object.fromEntries(formData.entries());
    }
  } catch {
    return jsonResponse({ error: "Invalid request payload." }, 400);
  }

  // Honeypot anti-bot check: pretend success without sending alerts
  if (body.website && String(body.website).trim() !== "") {
    return jsonResponse({ ok: true, detail: "Message received." }, 200);
  }

  const message = String(body.message || "").trim().slice(0, 1000);
  const finderName = String(body.finder_name || "").trim().slice(0, 80);
  const finderContact = String(body.finder_contact || "").trim().slice(0, 120);

  if (!message) {
    return jsonResponse({ error: "Please enter a message for the owner." }, 400);
  }

  // Per-IP hourly rate limiting
  const clientIp = request.headers.get("CF-Connecting-IP") || "unknown";
  const maxPerHour = Math.max(1, parseInt(env.MSG_RATE_LIMIT_PER_HOUR || "5", 10) || 5);
  const rlKey = `rl:${clientIp}:${slug}`;
  const currentCount = parseInt((await env.TAGS_KV.get(rlKey)) || "0", 10) || 0;
  if (currentCount >= maxPerHour) {
    return jsonResponse({ error: "Too many messages sent recently. Please try again later." }, 429);
  }
  await env.TAGS_KV.put(rlKey, String(currentCount + 1), { expirationTtl: 3600 });

  const lat = body.lat !== null && body.lat !== "" && body.lat !== undefined ? Number(body.lat) : null;
  const lng = body.lng !== null && body.lng !== "" && body.lng !== undefined ? Number(body.lng) : null;
  const accuracy = body.accuracy !== null && body.accuracy !== "" && body.accuracy !== undefined ? parseInt(body.accuracy, 10) : null;

  const validCoords =
    lat !== null &&
    lng !== null &&
    Number.isFinite(lat) &&
    Number.isFinite(lng) &&
    lat >= -90 &&
    lat <= 90 &&
    lng >= -180 &&
    lng <= 180;

  const event = {
    ...buildBaseEvent(request, "message"),
    finder_name: finderName || null,
    finder_contact: finderContact || null,
    message,
    lat: validCoords ? lat : null,
    lng: validCoords ? lng : null,
    accuracy: validCoords && Number.isFinite(accuracy) ? accuracy : null,
  };

  const work = (async () => {
    await appendScanEvent(env, slug, event);
    await dispatchAlerts(env, tag, event, fetchImpl);
  })();

  if (ctx && typeof ctx.waitUntil === "function") {
    ctx.waitUntil(work);
  } else {
    await work;
  }

  return jsonResponse({
    ok: true,
    detail: "Message sent to the owner! Thank you for your kindness.",
  });
}

export async function handleRequest(request, env, ctx, fetchImpl = fetch) {
  const url = new URL(request.url);
  const path = url.pathname.replace(/\/+$/, "") || "/";
  const siteName = env.SITE_NAME || "Lost & Found Tags";

  if (path === "/robots.txt") {
    return new Response("User-agent: *\nDisallow: /\n", {
      status: 200,
      headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "public, max-age=86400" },
    });
  }

  if (path === "/health") {
    return jsonResponse({ status: "ok", service: "qr-tag-edge" }, 200);
  }

  if (path === "/") {
    return htmlResponse(renderLandingPage(siteName), 200);
  }

  // Legacy GreenGeeks redirect support: /legacy/BobWesolowski.html -> /<random-slug>
  if (path.startsWith("/legacy/") && request.method === "GET") {
    const filename = decodeURIComponent(path.slice("/legacy/".length)).trim();
    if (!filename || filename.includes("/")) {
      return htmlResponse(renderMessagePage(siteName, "Tag Not Found", "This legacy tag link is invalid."), 404);
    }
    const mappedSlug =
      (await env.TAGS_KV.get(`legacy:${filename}`)) ||
      (await env.TAGS_KV.get(`legacy:${filename.toLowerCase()}`));
    if (!mappedSlug) {
      return htmlResponse(renderMessagePage(siteName, "Tag Not Found", "This legacy tag is not registered."), 404);
    }
    return new Response(null, {
      status: 302,
      headers: { Location: `/${mappedSlug}`, ...SECURITY_HEADERS },
    });
  }

  // Finder message submission: POST /<slug>/message
  const msgMatch = path.match(/^\/([a-z0-9]{4,24})\/message$/i);
  if (msgMatch && request.method === "POST") {
    return handleFinderMessage(env, msgMatch[1].toLowerCase(), request, ctx, fetchImpl);
  }

  // Tag viewer: GET /<slug> (or /t/<slug> alias)
  const rawSlug = path.startsWith("/t/") ? path.slice(3) : path.slice(1);
  if (SLUG_RE.test(rawSlug) && (request.method === "GET" || request.method === "HEAD")) {
    const slug = rawSlug.toLowerCase();
    const tag = await env.TAGS_KV.get(`tag:${slug}`, "json");
    if (!tag) {
      return htmlResponse(
        renderMessagePage(siteName, "Tag Not Found", "This QR tag is not active or does not exist."),
        404
      );
    }
    if (tag.status === "paused") {
      return htmlResponse(
        renderMessagePage(siteName, "Tag Temporarily Paused", "This item tag is currently paused by its owner."),
        200
      );
    }

    if (request.method === "GET") {
      const work = handleScanRecordAndAlert(env, tag, request, fetchImpl);
      if (ctx && typeof ctx.waitUntil === "function") {
        ctx.waitUntil(work);
      } else {
        await work;
      }
    }

    return htmlResponse(renderTagPage(tag, siteName), 200);
  }

  return htmlResponse(
    renderMessagePage(siteName, "Page Not Found", "Please scan a valid Lost & Found QR tag."),
    404
  );
}

export default {
  async fetch(request, env, ctx) {
    return handleRequest(request, env, ctx, fetch);
  },
};
