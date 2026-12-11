# QR Studio — Self-Hosted QR & Cloud-Resilient Lost-Item Tag Platform

A lightweight, **hybrid homelab + Cloudflare Edge** platform for managing:

1. **Dynamic Lost-Item Tags (Luggage, Backpacks, Key Fobs, Pets, Devices):**
   Edit contact info, toggle **Lost Mode** or **Privacy Relay Mode**, receive **instant scan alerts & finder messages with 1-tap GPS location**, and never reprint a physical tag when a phone number or email changes.
2. **Static QR Studio:**
   Generate, archive, and print **Wi-Fi** (WPA2/WPA3 Personal, WPA Enterprise, Open, Hidden SSID), **URL**, **vCard**, and **Plain Text** QR codes as crisp **PNG**, **SVG**, and **print-ready vector PDF** sheets.

---

## Why Hybrid Architecture?

Think about *when* a lost luggage tag gets scanned: **while you are traveling away from home.**  
If a lost-tag web page runs only on your home server and your house loses power or internet, the scanned tag fails to load.

**QR Studio solves this with a clean two-tier split — at `$0/month` on Cloudflare's Free Tier:**

```mermaid
flowchart TB
  subgraph HOME["Your Home Server / LAN / VPN (Never Exposed Publicly)"]
    BROWSER["Admin Browser<br/>https://qr.home.example.com/"] --> PROXY["Reverse Proxy (Caddy / Nginx)<br/>127.0.0.1:8010"]
    PROXY --> STUDIO["QR Studio (FastAPI + SQLite WAL)<br/>Tag CRUD · Static QRs · Vector PDF Sheets"]
  end

  subgraph EDGE["Cloudflare Global Edge (99.99% Uptime · Free Tier)"]
    KV[("Workers KV<br/>tag:<slug> JSON<br/>scans:<slug> log")]
    WORKER["Cloudflare Worker<br/>https://tag.example.com/<slug><br/>Mobile Card · Finder Form · GPS · Alerts"]
    KV <--> WORKER
  end

  subgraph WORLD["Finder's Phone Anywhere in the World"]
    PHONE["Phone Camera Scan"] -->|"HTTPS GET /<slug><br/>POST /<slug>/message"| WORKER
  end

  STUDIO -->|"1-Click Publish (<1s KV PUT)<br/>& Pull Scan Logs (KV GET)"| KV
  WORKER -->|"1. Cloud-Resilient Email<br/>(Resend Free Tier)"| EMAIL["Tag Owner Email"]
  WORKER -.->|"2. Optional Best-Effort Push<br/>(Home Assistant Webhook)"| HA["Home Assistant → Phone Push"]
```

- **99.99% global uptime:** Public tag pages run on **Cloudflare Workers + Workers KV** (`100k` req/day, `100k` KV reads/day, `1k` KV writes/day free). Even if your home server loses power or ISP connectivity, tags keep loading and email alerts keep firing.
- **Zero public exposure on your home server:** The private admin/generator UI (`QR Studio`) stays strictly on your LAN/VPN (`127.0.0.1:8010` behind Caddy/Nginx). Nothing from the public internet ever touches your home server for tag scans.
- **Privacy by default:** Every tag uses an unguessable **8-character Crockford Base32 random slug** (`tag.example.com/k7m2p9x4`), serves `X-Robots-Tag: noindex, nofollow, noarchive` + `robots.txt` (`Disallow: /`), filters bots/link-preview crawlers, and supports **Relay Only** mode (hides phone & email while letting finders message you and share GPS).

---

## Features

### Dynamic Lost-Item Tags
- **Instant `<1s` Publish to Cloudflare KV:** Edit phone, email, item label, reward badge, or instructions without reprinting the QR code.
- **Status Modes:** `Active` (blue banner), `LOST MODE` (urgent red banner), and `Paused` (hides contact info & disables messages).
- **Two Privacy Modes:**
  - **Direct:** Shows tap-to-call (`tel:`), tap-to-text (`sms:`), tap-to-email (`mailto:`), plus the finder message & GPS form.
  - **Relay Only:** Hides raw phone & email completely — finders contact you through the rate-limited message & 1-tap GPS form.
- **Anti-Spam & Bot Protection:** Ignores iMessage/WhatsApp/Slack/search-engine link previews, applies a configurable per-tag scan alert cooldown (`15 min` default), honeypot field, and per-IP message rate limiting (`5/hr` default).
- **Scan History & Finder Messages:** Stored in a KV ring buffer and synced locally into SQLite (`Sync Scans`) with timestamps, IP city/country, device summary, messages, and clickable Google Maps links when GPS is shared.
- **Legacy HTML Redirect Route (`/legacy/<filename>`):** Seamlessly redirect old static bag-tag links (e.g. from shared web hosting via `.htaccess`) into your new random-slug Edge tags.

### Static QR Studio & Vector Print Sheets
- **Wi-Fi QR Generator:** Supports WPA2/WPA3 Personal, WPA Enterprise (EAP username + password), Open networks, and Hidden SSIDs with proper `WIFI:` URI escaping.
- **URL, vCard & Plain Text QRs:** Live preview, saved SQLite library, high error correction (`H`, 30% damage tolerance), and **PNG / SVG** downloads.
- **Built-In Print-Ready Vector PDF Sheets (US Letter, ReportLab):**
  - **Luggage Tag (`3.5" × 2.0"`, 8/page)** — bold header, vector QR, short fallback URL, reward badge, and crop marks
  - **Key Fob Mini (`1.5" × 1.5"`, 15/page)** — compact QR with both square crop marks and circular trim guides
  - **Tabletop Wi-Fi Sign (`4.0" × 6.0"`, 2/page)** — framed guest Wi-Fi card with optional printed password toggle
  - **Batch PDF Print:** Select multiple tags and export them onto a single sheet.

---

## Tech Stack

- **Local Studio:** Python `3.11+`, **FastAPI**, **Uvicorn**, **SQLAlchemy + SQLite (WAL mode)**, **qrcode + Pillow**, **ReportLab** (vector PDFs), vanilla HTML/CSS/JS SPA (no Node build step for the UI).
- **Public Edge:** **Cloudflare Workers** (zero-dependency ES Modules JS, zero external CDN fonts so cards load fast on weak airport/roaming cellular) + **Workers KV**.
- **Alerting (Optional):** **Resend** Free Tier (`3,000` emails/month via HTTPS API) + optional best-effort **Home Assistant** webhook push.

---

## Quick Start & Self-Hosting Guide

### Prerequisites
- A Linux home server / Raspberry Pi / VM with **Python `3.11+`** and **Node.js `20+`** (Node is only used for `wrangler` Worker deployment & Worker tests).
- A domain managed on **Cloudflare** (Free plan works great).
- *(Optional, for email alerts)* A free **[Resend](https://resend.com/)** account with your domain verified.

---

### Step 1 — Clone & Run QR Studio Locally

```bash
git clone https://github.com/BillAC/qr-studio.git
cd qr-studio

python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

cp .env.example .env
chmod 600 .env
```

Edit `.env` and set your domain (`PUBLIC_TAG_BASE_URL=https://tag.yourdomain.com`). You can start QR Studio immediately in local mode (Static QRs, PDF generation, and draft Lost Tags all work before connecting Cloudflare):

```bash
.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8010
```

Open `http://127.0.0.1:8010/` (OpenAPI docs at `http://127.0.0.1:8010/docs`).

---

### Step 2 — Create a Scoped Cloudflare API Token

In the **Cloudflare Dashboard → Manage Account → Account API Tokens → Create Custom Token**, add two policies:
1. **Policy 1 (Entire Account):**
   - `Workers KV Storage Write`
   - `Workers Scripts Write`
2. **Policy 2 (Specific Domain → `yourdomain.com`):**
   - `Workers Routes Write`
   - `DNS Write`

Save the token in `.env` as `CLOUDFLARE_API_TOKEN` along with your `CLOUDFLARE_ACCOUNT_ID`.

---

### Step 3 — Create KV Namespace & Deploy the Cloudflare Worker

```bash
cd worker
cp wrangler.toml.example wrangler.toml
# Edit wrangler.toml: set pattern = "tag.yourdomain.com", SITE_NAME, and ALERT_FROM_EMAIL

npm install

# Load your Cloudflare credentials from ../.env
set -a && source ../.env && set +a

# 1. Create the Workers KV namespace
npx wrangler kv namespace create TAGS_KV
# Copy the returned "id" into BOTH:
#   - worker/wrangler.toml  (id = "...")
#   - .env                  (CLOUDFLARE_KV_NAMESPACE_ID=...)

# 2. Deploy the Worker & auto-bind https://tag.yourdomain.com
npx wrangler deploy
```

Verify the live edge endpoint:
```bash
curl -sS https://tag.yourdomain.com/health
# {"status":"ok","service":"qr-tag-edge"}
```

Restart QR Studio so it loads `CLOUDFLARE_KV_NAMESPACE_ID`, open QR Studio, verify the green **☁️ Cloudflare KV Connected** badge, create a tag, and click **☁️ Publish**!

---

### Step 4 — Enable Cloud-Resilient Email & Push Alerts (Optional)

Tags, scan logging, and the finder message form work out of the box. To also receive **instant email alerts** (even if your home server is offline) and **Home Assistant mobile push alerts**:

1. Sign up for a free **[Resend](https://resend.com/)** account, add `yourdomain.com`, add the DKIM/SPF DNS records in Cloudflare DNS, and generate a Resend API key.
2. Push encrypted secrets to your Cloudflare Worker:
   ```bash
   cd worker
   set -a && source ../.env && set +a

   npx wrangler secret put RESEND_API_KEY
   npx wrangler secret put ADMIN_BCC_EMAIL     # optional: BCC yourself on friends' tags
   npx wrangler secret put HA_WEBHOOK_URL      # optional: https://ha.yourdomain.com/api/webhook/<id>
   npx wrangler secret put HA_WEBHOOK_SECRET   # optional: sent in X-Tag-Webhook-Secret header
   ```

---

### Step 5 — Run Permanently with `systemd --user` & Caddy (Linux)

1. Copy the example unit files from [`systemd/`](./systemd/) into `~/.config/systemd/user/` (removing `.example` and adjusting `/path/to/qr-studio`):
   ```bash
   mkdir -p ~/.config/systemd/user
   cp systemd/qr-studio.service.example ~/.config/systemd/user/qr-studio.service
   cp systemd/qr-studio-backup.service.example ~/.config/systemd/user/qr-studio-backup.service
   cp systemd/qr-studio-backup.timer.example ~/.config/systemd/user/qr-studio-backup.timer
   # Edit paths inside the 3 files, then enable:
   systemctl --user daemon-reload
   systemctl --user enable --now qr-studio.service qr-studio-backup.timer
   sudo loginctl enable-linger "$USER"
   ```
2. Reverse-proxy `127.0.0.1:8010` on your **private LAN/VPN only** (example **Caddyfile** snippet):
   ```caddy
   qr.home.yourdomain.com {
       reverse_proxy 127.0.0.1:8010
   }
   ```
   > **Security Reminder:** Never expose the QR Studio admin UI (`:8010`) directly to the public internet without an authentication gate (like Cloudflare Zero Trust Access or a VPN). Only the Cloudflare Worker (`tag.yourdomain.com`) should be public.

---

### Optional: Redirecting Legacy Static HTML Bag Tags

If you previously hosted static `.html` contact cards (e.g. `https://oldsite.com/lost/alex.html`), set each tag's **Legacy HTML Filename** in QR Studio (`alex.html`), publish it, and replace your old `/lost/` HTML files with a 2-line `.htaccess` redirect:

```apache
RewriteEngine On
RewriteRule ^([^/]+\.html)$ https://tag.yourdomain.com/legacy/$1 [R=302,L]
```

Old physical QR tags will automatically redirect to your new Cloudflare Edge tag page without reprinting!

---

## Running the Test Suites

Both the Python backend and the Cloudflare Worker include fast, self-contained unit test suites:

```bash
# Python backend & API tests (FastAPI, SQLite, QR PNG/SVG, ReportLab PDFs, importer)
.venv/bin/python -m unittest discover -s tests -p 'test_*.py' -v

# Cloudflare Worker tests (routes, privacy modes, bot filter, cooldown, rate limit, alerts)
cd worker && npm test
```

---

## Project Structure

```text
qr-studio/
├── main.py                  # FastAPI REST API + SPA server
├── config.py                # Environment configuration loader
├── database.py              # SQLite WAL engine & session factory
├── models.py                # SQLAlchemy models, Crockford Base32 slugs & publish hashes
├── cf_kv_client.py          # Cloudflare Workers KV REST API client
├── qr_renderer.py           # PNG/SVG QR renderer + Wi-Fi & vCard payload builders
├── pdf_generator.py         # ReportLab vector PDF tag & Wi-Fi sign generator
├── import_greengeeks.py     # Optional legacy static HTML tag importer
├── backup.sh                # Daily WAL-safe SQLite online backup script
├── static/                  # Vanilla HTML/CSS/JS dark-mode web UI
├── systemd/                 # Example systemd --user service & backup timer units
├── tests/                   # Python unittest suite
└── worker/                  # Cloudflare Worker (tag.yourdomain.com)
    ├── wrangler.toml.example
    ├── src/
    │   ├── index.js         # Router, bot filter, KV scan ring buffer, rate limiter
    │   ├── template.js      # Zero-CDN mobile lost-item card + 1-tap GPS form
    │   └── notify.js        # Resend email API + best-effort Home Assistant webhook
    └── test/
        └── worker.test.js   # Node built-in test runner suite
```

---

## Credits & Attribution

- **Concept, Homelab Architecture & Stewardship:** William Coetzee ([@BillAC](https://github.com/BillAC))
- **Architecture, Full-Stack Implementation & Documentation:** Designed and built collaboratively with **Antigravity** (powered by **Google DeepMind's Gemini**), who engineered the hybrid FastAPI + SQLite + ReportLab QR Studio backend, vanilla JS frontend, Cloudflare Workers + KV edge runtime, Resend/Home Assistant alerting pipeline, and automated test suites.

---

## License

Released under the [MIT License](./LICENSE).
