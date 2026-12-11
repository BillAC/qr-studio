/**
 * HTML rendering helpers for public lost-item tag pages.
 * Zero external CDN dependencies so pages render fast on weak cellular/roaming connections.
 */

export function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function sanitizeTel(phone) {
  return String(phone ?? "").replace(/[^0-9+*#,;-]/g, "");
}

const TAG_BADGES = {
  bag: { icon: "🎒", text: "BAG TAG" },
  luggage: { icon: "🧳", text: "LUGGAGE TAG" },
  keyfob: { icon: "🔑", text: "KEY FOB TAG" },
  pet: { icon: "🐾", text: "PET TAG" },
  device: { icon: "💻", text: "DEVICE TAG" },
  other: { icon: "🏷️", text: "ITEM TAG" },
};

const BASE_STYLES = `
:root {
  --primary: #2563eb;
  --primary-dark: #1d4ed8;
  --accent: #16a34a;
  --danger: #dc2626;
  --warn: #d97706;
  --bg: linear-gradient(145deg, #e0f2fe 0%, #f0fdf4 100%);
  --card: #ffffff;
  --text: #0f172a;
  --muted: #64748b;
  --border: #e2e8f0;
  --soft: #f8fafc;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  background: var(--bg);
  color: var(--text);
  min-height: 100vh;
  display: flex;
  justify-content: center;
  align-items: center;
  padding: 18px;
}
.card {
  width: 100%;
  max-width: 420px;
  background: var(--card);
  border-radius: 22px;
  box-shadow: 0 22px 45px rgba(15, 23, 42, 0.13);
  overflow: hidden;
}
.banner {
  background: var(--primary);
  color: #fff;
  text-align: center;
  padding: 16px 18px;
  font-weight: 700;
  letter-spacing: 0.6px;
  font-size: 0.98rem;
}
.banner.lost {
  background: var(--danger);
}
.banner.paused {
  background: #475569;
}
.header {
  text-align: center;
  padding: 20px 22px 10px;
}
.header .emoji { font-size: 2.2rem; line-height: 1; margin-bottom: 8px; }
.header h1 { margin: 0; font-size: 1.35rem; }
.header p { margin: 6px 0 0; color: var(--muted); font-size: 0.92rem; }
.content { padding: 14px 22px 22px; }
.info { margin-bottom: 14px; }
.label {
  display: block;
  font-size: 0.72rem;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  color: var(--muted);
  font-weight: 700;
}
.value {
  display: block;
  margin-top: 3px;
  font-size: 1.06rem;
  font-weight: 600;
  color: var(--text);
  word-break: break-word;
}
a.value { color: var(--primary); text-decoration: none; }
.note-box {
  background: var(--soft);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 12px 14px;
  font-size: 0.92rem;
  line-height: 1.45;
  margin-bottom: 16px;
}
.reward-pill {
  display: inline-block;
  margin-top: 8px;
  background: #dcfce7;
  color: #166534;
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 0.82rem;
  font-weight: 700;
}
.actions {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(96px, 1fr));
  gap: 8px;
  margin: 14px 0 18px;
}
.btn {
  display: inline-flex;
  justify-content: center;
  align-items: center;
  gap: 5px;
  padding: 11px 12px;
  border-radius: 12px;
  font-weight: 600;
  font-size: 0.93rem;
  text-decoration: none;
  border: none;
  cursor: pointer;
  color: #fff;
}
.btn-call { background: var(--primary); }
.btn-sms { background: #0ea5e9; }
.btn-email { background: var(--accent); }
.btn-gps {
  width: 100%;
  background: #f1f5f9;
  color: var(--text);
  border: 1px solid var(--border);
  margin-bottom: 10px;
}
.btn-submit {
  width: 100%;
  background: var(--primary-dark);
  padding: 12px;
}
.btn:disabled { opacity: 0.6; cursor: wait; }
.divider {
  border: 0;
  border-top: 1px solid var(--border);
  margin: 18px 0 14px;
}
.form-title {
  margin: 0 0 6px;
  font-size: 1rem;
}
.form-hint {
  margin: 0 0 12px;
  font-size: 0.84rem;
  color: var(--muted);
}
.field { margin-bottom: 10px; }
.field input, .field textarea {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid #cbd5e1;
  border-radius: 10px;
  font-family: inherit;
  font-size: 0.94rem;
  color: var(--text);
  background: #fff;
}
.field textarea { min-height: 76px; resize: vertical; }
.hp-field {
  position: absolute;
  left: -9999px;
  width: 1px;
  height: 1px;
  opacity: 0;
}
.status-msg {
  margin-top: 10px;
  padding: 10px 12px;
  border-radius: 10px;
  font-size: 0.88rem;
  font-weight: 600;
  display: none;
}
.status-msg.ok { display: block; background: #dcfce7; color: #166534; }
.status-msg.err { display: block; background: #fee2e2; color: #991b1b; }
.gps-pill {
  font-size: 0.8rem;
  color: #166534;
  margin: -4px 0 10px;
  display: none;
}
.footer {
  background: #fef2f2;
  color: #b91c1c;
  text-align: center;
  padding: 13px 16px;
  font-size: 0.88rem;
  font-weight: 600;
}
`;

export function renderLandingPage(siteName) {
  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="robots" content="noindex, nofollow">
  <title>${escapeHtml(siteName)}</title>
  <style>${BASE_STYLES}</style>
</head>
<body>
  <div class="card">
    <div class="banner">🏷️ ${escapeHtml(siteName)}</div>
    <div class="header">
      <div class="emoji">📱</div>
      <h1>Lost &amp; Found Tag Service</h1>
      <p>Scan the QR code printed on a bag or key tag to view owner contact details and send a message.</p>
    </div>
    <div class="footer">No directory listing is published on this domain.</div>
  </div>
</body>
</html>`;
}

export function renderMessagePage(title, heading, message, bannerClass = "paused") {
  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="robots" content="noindex, nofollow">
  <title>${escapeHtml(title)}</title>
  <style>${BASE_STYLES}</style>
</head>
<body>
  <div class="card">
    <div class="banner ${escapeHtml(bannerClass)}">🏷️ ${escapeHtml(title)}</div>
    <div class="header">
      <div class="emoji">🔍</div>
      <h1>${escapeHtml(heading)}</h1>
      <p>${escapeHtml(message)}</p>
    </div>
    <div class="content"></div>
  </div>
</body>
</html>`;
}

export function renderTagPage(tag, siteName) {
  const badge = TAG_BADGES[tag.tag_type] || TAG_BADGES.bag;
  const isLost = tag.status === "lost";
  const isRelayOnly = tag.privacy_mode === "relay_only";
  const bannerClass = isLost ? "lost" : "";
  const bannerText = isLost
    ? `🚨 LOST ITEM — PLEASE HELP`
    : `${badge.icon} ${badge.text}`;

  const displayName = isRelayOnly
    ? (tag.owner_display_name || tag.owner_name || "Item Owner")
    : (tag.owner_name || tag.owner_display_name || "Item Owner");

  const telHref = sanitizeTel(tag.phone);
  const hasPhone = !isRelayOnly && Boolean(telHref);
  const hasEmail = !isRelayOnly && Boolean(tag.email);

  const directContactBlock = !isRelayOnly
    ? `
      ${hasPhone ? `
      <div class="info">
        <span class="label">Phone</span>
        <a href="tel:${escapeHtml(telHref)}" class="value">${escapeHtml(tag.phone)}</a>
      </div>` : ""}
      ${hasEmail ? `
      <div class="info">
        <span class="label">Email</span>
        <a href="mailto:${escapeHtml(tag.email)}" class="value">${escapeHtml(tag.email)}</a>
      </div>` : ""}
      ${(hasPhone || hasEmail) ? `
      <div class="actions">
        ${hasPhone ? `<a href="tel:${escapeHtml(telHref)}" class="btn btn-call">📞 Call</a>` : ""}
        ${hasPhone ? `<a href="sms:${escapeHtml(telHref)}" class="btn btn-sms">💬 Text</a>` : ""}
        ${hasEmail ? `<a href="mailto:${escapeHtml(tag.email)}" class="btn btn-email">✉️ Email</a>` : ""}
      </div>` : ""}
    `
    : `
      <div class="note-box">
        🔒 <strong>Privacy-protected tag:</strong> Use the quick form below to message the owner directly — they will be alerted immediately.
      </div>
    `;

  const noteHtml = tag.note || tag.reward_text
    ? `<div class="note-box">
        ${tag.note ? `<div>${escapeHtml(tag.note)}</div>` : ""}
        ${tag.reward_text ? `<div class="reward-pill">🎁 ${escapeHtml(tag.reward_text)}</div>` : ""}
      </div>`
    : "";

  const slugEsc = escapeHtml(tag.slug);

  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="robots" content="noindex, nofollow">
  <title>Lost Item - Contact Owner | ${escapeHtml(siteName)}</title>
  <style>${BASE_STYLES}</style>
</head>
<body>
  <div class="card">
    <div class="banner ${bannerClass}">${escapeHtml(bannerText)}</div>
    <div class="header">
      <div class="emoji">📍</div>
      <h1>If Found, Please Contact</h1>
      <p>${tag.label ? escapeHtml(tag.label) : "This item belongs to:"}</p>
    </div>

    <div class="content">
      <div class="info">
        <span class="label">Owner</span>
        <span class="value">${escapeHtml(displayName)}</span>
      </div>

      ${noteHtml}
      ${directContactBlock}

      <hr class="divider">
      <h2 class="form-title">Send a Message to the Owner</h2>
      <p class="form-hint">Share where the item is or how to reach you. Optionally attach your GPS location.</p>

      <form id="finder-form" method="post" action="/${slugEsc}/message">
        <div class="hp-field" aria-hidden="true">
          <label for="website">Leave blank</label>
          <input id="website" name="website" type="text" tabindex="-1" autocomplete="off">
        </div>
        <div class="field">
          <input name="finder_name" type="text" maxlength="80" placeholder="Your name (optional)">
        </div>
        <div class="field">
          <input name="finder_contact" type="text" maxlength="120" placeholder="Your phone or email so owner can reply">
        </div>
        <div class="field">
          <textarea name="message" maxlength="1000" required placeholder="Where did you find it, or where can the owner pick it up?"></textarea>
        </div>
        <input type="hidden" id="lat" name="lat" value="">
        <input type="hidden" id="lng" name="lng" value="">
        <input type="hidden" id="accuracy" name="accuracy" value="">
        <button type="button" id="gps-btn" class="btn btn-gps">📍 Attach My Current Location (Optional)</button>
        <div id="gps-pill" class="gps-pill"></div>
        <button type="submit" id="submit-btn" class="btn btn-submit">Send Message to Owner</button>
        <div id="status-msg" class="status-msg"></div>
      </form>
    </div>

    <div class="footer">Thank you for your honesty and kindness ❤️</div>
  </div>

  <script>
    (function () {
      var gpsBtn = document.getElementById("gps-btn");
      var gpsPill = document.getElementById("gps-pill");
      var latEl = document.getElementById("lat");
      var lngEl = document.getElementById("lng");
      var accEl = document.getElementById("accuracy");
      var form = document.getElementById("finder-form");
      var submitBtn = document.getElementById("submit-btn");
      var statusMsg = document.getElementById("status-msg");

      if (gpsBtn) {
        gpsBtn.addEventListener("click", function () {
          if (!navigator.geolocation) {
            gpsPill.style.display = "block";
            gpsPill.style.color = "#991b1b";
            gpsPill.textContent = "Location is not supported by this browser.";
            return;
          }
          gpsBtn.disabled = true;
          gpsBtn.textContent = "Locating...";
          navigator.geolocation.getCurrentPosition(
            function (pos) {
              latEl.value = pos.coords.latitude.toFixed(6);
              lngEl.value = pos.coords.longitude.toFixed(6);
              accEl.value = Math.round(pos.coords.accuracy || 0);
              gpsBtn.disabled = false;
              gpsBtn.textContent = "✅ Location Attached (Tap to Refresh)";
              gpsPill.style.display = "block";
              gpsPill.style.color = "#166534";
              gpsPill.textContent = "Coordinates ready (" + latEl.value + ", " + lngEl.value + ", ±" + accEl.value + "m)";
            },
            function (err) {
              gpsBtn.disabled = false;
              gpsBtn.textContent = "📍 Attach My Current Location (Optional)";
              gpsPill.style.display = "block";
              gpsPill.style.color = "#991b1b";
              gpsPill.textContent = "Could not get location (" + (err.message || "permission denied") + "). You can still send a message.";
            },
            { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 }
          );
        });
      }

      if (form) {
        form.addEventListener("submit", function (e) {
          e.preventDefault();
          submitBtn.disabled = true;
          submitBtn.textContent = "Sending...";
          statusMsg.className = "status-msg";
          statusMsg.textContent = "";

          var payload = {
            finder_name: form.finder_name.value.trim(),
            finder_contact: form.finder_contact.value.trim(),
            message: form.message.value.trim(),
            lat: latEl.value ? parseFloat(latEl.value) : null,
            lng: lngEl.value ? parseFloat(lngEl.value) : null,
            accuracy: accEl.value ? parseInt(accEl.value, 10) : null,
            website: form.website.value
          };

          fetch(form.action, {
            method: "POST",
            headers: { "Content-Type": "application/json", "Accept": "application/json" },
            body: JSON.stringify(payload)
          })
          .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, data: d }; }); })
          .then(function (res) {
            submitBtn.disabled = false;
            submitBtn.textContent = "Send Message to Owner";
            if (res.ok) {
              statusMsg.className = "status-msg ok";
              statusMsg.textContent = res.data.detail || "Message sent! Thank you for helping return this item.";
              form.reset();
              latEl.value = "";
              lngEl.value = "";
              accEl.value = "";
              gpsPill.style.display = "none";
              gpsBtn.textContent = "📍 Attach My Current Location (Optional)";
            } else {
              statusMsg.className = "status-msg err";
              statusMsg.textContent = res.data.error || "Could not send message. Please try again.";
            }
          })
          .catch(function () {
            submitBtn.disabled = false;
            submitBtn.textContent = "Send Message to Owner";
            statusMsg.className = "status-msg err";
            statusMsg.textContent = "Network error — please try again or use Call/Email above.";
          });
        });
      }
    })();
  </script>
</body>
</html>`;
}
