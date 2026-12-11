import test from "node:test";
import assert from "node:assert/strict";
import { handleRequest } from "../src/index.js";

function createMockKV(initial = {}) {
  const store = new Map(Object.entries(initial));
  return {
    store,
    async get(key, type) {
      const val = store.get(key);
      if (val === undefined) return null;
      return type === "json" ? JSON.parse(val) : val;
    },
    async put(key, value) {
      store.set(key, String(value));
    },
    async delete(key) {
      store.delete(key);
    },
  };
}

function makeCtx() {
  const pending = [];
  return {
    waitUntil(p) {
      pending.push(Promise.resolve(p));
    },
    async flush() {
      await Promise.all(pending);
    },
  };
}

const SAMPLE_TAG = {
  slug: "k7m2p9x4",
  tag_type: "bag",
  label: "Alex's Travel Backpack",
  status: "active",
  privacy_mode: "direct",
  owner_name: "Alex Taylor",
  owner_display_name: "Alex T.",
  phone: "+1-555-123-4567",
  email: "alex@example.com",
  note: "Please call or text if found!",
  reward_text: "Reward offered",
  notify_on_scan: true,
};

test("GET /robots.txt disallows all indexing", async () => {
  const env = { TAGS_KV: createMockKV() };
  const resp = await handleRequest(new Request("https://tag.example.com/robots.txt"), env);
  assert.equal(resp.status, 200);
  const text = await resp.text();
  assert.match(text, /Disallow:\s*\//);
});

test("GET /<slug> renders direct card with noindex and triggers Resend + HA alerts once within cooldown", async () => {
  const kv = createMockKV({ "tag:k7m2p9x4": JSON.stringify(SAMPLE_TAG) });
  const env = {
    TAGS_KV: kv,
    RESEND_API_KEY: "re_test_123",
    HA_WEBHOOK_URL: "https://ha.example.com/api/webhook/test",
    HA_WEBHOOK_SECRET: "sec123",
    SCAN_ALERT_COOLDOWN_SEC: "900",
  };
  const calls = [];
  const mockFetch = async (url, init) => {
    calls.push({ url, init });
    return new Response(JSON.stringify({ id: "ok" }), { status: 200 });
  };

  const req = new Request("https://tag.example.com/k7m2p9x4", {
    headers: { "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)" },
  });
  const ctx1 = makeCtx();
  const resp1 = await handleRequest(req, env, ctx1, mockFetch);
  await ctx1.flush();

  assert.equal(resp1.status, 200);
  assert.match(resp1.headers.get("X-Robots-Tag"), /noindex/);
  const html = await resp1.text();
  assert.match(html, /Alex Taylor/);
  assert.match(html, /tel:\+1-555-123-4567/);
  assert.match(html, /Reward offered/);

  // Should have called Resend + HA webhook once
  assert.equal(calls.length, 2);
  assert.equal(calls[0].url, "https://api.resend.com/emails");
  assert.equal(calls[1].url, "https://ha.example.com/api/webhook/test");

  // Scan recorded in KV
  const scans = await kv.get("scans:k7m2p9x4", "json");
  assert.equal(scans.length, 1);
  assert.equal(scans[0].type, "scan");
  assert.equal(scans[0].ua_summary, "iPhone");

  // Second immediate scan should record in KV but NOT re-trigger alerts due to cooldown
  const ctx2 = makeCtx();
  await handleRequest(req, env, ctx2, mockFetch);
  await ctx2.flush();
  assert.equal(calls.length, 2);
  const scansAfter = await kv.get("scans:k7m2p9x4", "json");
  assert.equal(scansAfter.length, 2);
});

test("Bot user agents do not trigger scan logs or alerts", async () => {
  const kv = createMockKV({ "tag:k7m2p9x4": JSON.stringify(SAMPLE_TAG) });
  const env = { TAGS_KV: kv, RESEND_API_KEY: "re_test_123" };
  let fetchCount = 0;
  const mockFetch = async () => {
    fetchCount++;
    return new Response("ok", { status: 200 });
  };

  const req = new Request("https://tag.example.com/k7m2p9x4", {
    headers: { "User-Agent": "WhatsApp/2.24.1 N" },
  });
  const ctx = makeCtx();
  const resp = await handleRequest(req, env, ctx, mockFetch);
  await ctx.flush();
  assert.equal(resp.status, 200);
  assert.equal(fetchCount, 0);
  assert.equal(await kv.get("scans:k7m2p9x4"), null);
});

test("relay_only privacy mode hides raw phone and email", async () => {
  const relayTag = { ...SAMPLE_TAG, privacy_mode: "relay_only", status: "lost" };
  const kv = createMockKV({ "tag:k7m2p9x4": JSON.stringify(relayTag) });
  const env = { TAGS_KV: kv };
  const resp = await handleRequest(new Request("https://tag.example.com/k7m2p9x4"), env);
  const html = await resp.text();
  assert.equal(resp.status, 200);
  assert.match(html, /LOST ITEM/);
  assert.match(html, /Alex T\./);
  assert.doesNotMatch(html, /555-123-4567/);
  assert.doesNotMatch(html, /alex@example\.com/);
});

test("paused tag shows paused notice and blocks messages", async () => {
  const pausedTag = { ...SAMPLE_TAG, status: "paused" };
  const kv = createMockKV({ "tag:k7m2p9x4": JSON.stringify(pausedTag) });
  const env = { TAGS_KV: kv };
  const getResp = await handleRequest(new Request("https://tag.example.com/k7m2p9x4"), env);
  assert.equal(getResp.status, 200);
  assert.match(await getResp.text(), /Temporarily Paused/);

  const postResp = await handleRequest(
    new Request("https://tag.example.com/k7m2p9x4/message", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: "Found it" }),
    }),
    env
  );
  assert.equal(postResp.status, 404);
});

test("POST /<slug>/message sends immediate alert with GPS map link and enforces rate limit + honeypot", async () => {
  const kv = createMockKV({ "tag:k7m2p9x4": JSON.stringify(SAMPLE_TAG) });
  const env = { TAGS_KV: kv, RESEND_API_KEY: "re_test_123", MSG_RATE_LIMIT_PER_HOUR: "2" };
  const emails = [];
  const mockFetch = async (_url, init) => {
    emails.push(JSON.parse(init.body));
    return new Response("ok", { status: 200 });
  };

  // Honeypot spam should be silently ignored
  const spamCtx = makeCtx();
  const spamResp = await handleRequest(
    new Request("https://tag.example.com/k7m2p9x4/message", {
      method: "POST",
      headers: { "Content-Type": "application/json", "CF-Connecting-IP": "1.2.3.4" },
      body: JSON.stringify({ message: "Buy crypto", website: "http://spam.test" }),
    }),
    env,
    spamCtx,
    mockFetch
  );
  await spamCtx.flush();
  assert.equal(spamResp.status, 200);
  assert.equal(emails.length, 0);

  // Legit finder message with GPS
  const ctx = makeCtx();
  const resp = await handleRequest(
    new Request("https://tag.example.com/k7m2p9x4/message", {
      method: "POST",
      headers: { "Content-Type": "application/json", "CF-Connecting-IP": "1.2.3.4" },
      body: JSON.stringify({
        finder_name: "Alex",
        finder_contact: "555-999-0000",
        message: "Left with Gate B12 agent",
        lat: 42.3656,
        lng: -71.0096,
        accuracy: 18,
      }),
    }),
    env,
    ctx,
    mockFetch
  );
  await ctx.flush();
  assert.equal(resp.status, 200);
  assert.equal(emails.length, 1);
  assert.match(emails[0].subject, /LOST ITEM MESSAGE/);
  assert.match(emails[0].text, /maps\.google\.com\/\?q=42\.365600,-71\.009600/);

  // 2nd message allowed, 3rd rate-limited (429)
  const r2 = await handleRequest(
    new Request("https://tag.example.com/k7m2p9x4/message", {
      method: "POST",
      headers: { "Content-Type": "application/json", "CF-Connecting-IP": "1.2.3.4" },
      body: JSON.stringify({ message: "Still at gate B12" }),
    }),
    env,
    makeCtx(),
    mockFetch
  );
  assert.equal(r2.status, 200);

  const r3 = await handleRequest(
    new Request("https://tag.example.com/k7m2p9x4/message", {
      method: "POST",
      headers: { "Content-Type": "application/json", "CF-Connecting-IP": "1.2.3.4" },
      body: JSON.stringify({ message: "Third message" }),
    }),
    env,
    makeCtx(),
    mockFetch
  );
  assert.equal(r3.status, 429);
});

test("GET /legacy/<filename> redirects to random slug", async () => {
  const kv = createMockKV({ "legacy:alex.html": "k7m2p9x4" });
  const env = { TAGS_KV: kv };
  const resp = await handleRequest(new Request("https://tag.example.com/legacy/alex.html"), env);
  assert.equal(resp.status, 302);
  assert.equal(resp.headers.get("Location"), "/k7m2p9x4");
});
