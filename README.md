# 🤖 Bot Telegram Pribadi untuk iVAS

Bot Telegram **private** (khusus kamu) untuk mengelola akun [iVAS](https://www.ivasms.com) lewat **Developer API resmi** — bukan scraping. Semua SMS masuk/OTP di akunmu bisa dilihat, dicari, dan **diteruskan otomatis ke grup Telegram**.

## ✨ Fitur

| Kategori | Perintah | Keterangan |
|---|---|---|
| Bantuan | `/start` `/help` | Daftar semua perintah |
| Status | `/status` | Cek koneksi API, rate limit tersisa, status watcher |
| SMS | `/sms [n]` | SMS masuk terbaru hari ini (default 10) |
| | `/smsd 2026-12-18` | SMS pada tanggal tertentu |
| OTP | `/otp` | OTP hari ini **dengan kode diekstrak otomatis** |
| Nomor | `/numbers [halaman] [kata]` | Daftar nomor + rate, bisa dicari (`/numbers 2 MOZAMBIQUE`) |
| | `/num 258840000001` | Semua SMS satu nomor |
| Statistik | `/stats [7d/30d/92d] [day/week/month]` | Earning + breakdown periode |
| | `/top` | Top 10 nomor berdasarkan pesan |
| Notifikasi | `/watch on` / `/watch off` | Nyalakan/matikan watcher SMS baru |
| | `/watch target` | **Lakukan di grup** → OTP baru masuk ke grup itu |
| Filter | `/watch filter google` | Hanya forward SMS yang cocok keyword |
| | `/watch filters` `unfilter` `clearfilters` | Kelola filter |
| Nomor watch | `/watch number 258...` dst. | Pantau hanya nomor tertentu |

**Keamanan:** bot hanya merespons `OWNER_IDS` (kamu). Orang lain diabaikan diam-diam. API key tidak pernah dicetak ke chat.

**Rate limit:** iVAS membatasi 10 req/menit/akun. Bot otomatis throttle ke 9 req/menit + patuh `Retry-After`.

## 📦 Struktur

```
ivas-bot/
├── bot.py            # Bot Telegram utama (long polling + watcher thread)
├── ivas_api.py       # Client API iVAS v1 (throttle, retry 429, error terstruktur)
├── otp_parser.py     # Ekstraksi kode OTP dari isi SMS
├── config.py         # Konfigurasi dari .env
├── store.py          # State persisten (seen messages, filter) — data/state.json
├── formatters.py     # Format pesan Telegram (aman HTML-escape)
├── test_bot.py       # 13 unit test
├── Dockerfile / docker-compose.yml
├── render.yaml       # Deploy 1-klik ke Render.com
├── Procfile           # Deploy ke Railway/Fly.io/Heroku-style
└── .env.example      # Template konfigurasi
```

## 🚀 Cara Pakai (Lokal)

1. **Buat bot Telegram:** chat [@BotFather](https://t.me/BotFather) → `/newbot` → simpan token.
2. **Ambil user ID kamu:** chat [@userinfobot](https://t.me/userinfobot) → simpan ID-mu.
3. **Ambil API key iVAS:** dashboard iVAS → *Developer API* → Generate key (`sk_live_...`).
4. **Setup:**
   ```bash
   cd ivas-bot
   cp .env.example .env
   # edit .env: isi IVAS_API_KEY, TELEGRAM_BOT_TOKEN, OWNER_IDS
   pip install -r requirements.txt
   python bot.py
   ```
5. **Notifikasi OTP ke grup:** tambahkan bot ke grup → **jadikan admin (minimal bisa kirim pesan)** → kirim `/watch target` **di grup itu**.

## 🐳 Docker

```bash
cp .env.example .env   # isi dulu
docker compose up -d --build
```

## ☁️ Hosting Gratis (pilih satu)

### Render.com (paling gampang, free tier)
1. Push folder ini ke repo GitHub **private** (`.env` sudah masuk `.gitignore` — jangan dipaksa-commit!).
2. [render.com](https://render.com) → New → **Web Service** → hubungkan repo.
3. Render mendeteksi `render.yaml` otomatis. Tambahkan Environment Variables: `IVAS_API_KEY`, `TELEGRAM_BOT_TOKEN`, `OWNER_IDS`.
4. Deploy. Selesai — bot jalan 24/7.

> ⚠️ Free tier Render "sleep" setelah idle. Karena bot ini *long polling* (bukan webhook), saat sleep bot tidak menerima perintah. Solusi: pakai cron ping eksternal (mis. cron-job.org ke health check tiap 5 menit) atau upgrade ke starter.

### Railway.app
- New Project → Deploy from GitHub → set env vars → start command `python bot.py`.

### Fly.io
```bash
fly launch --no-deploy
fly secrets set IVAS_API_KEY=... TELEGRAM_BOT_TOKEN=... OWNER_IDS=...
fly deploy
```

### VPS (Ubuntu)
```bash
sudo apt install python3-pip
git clone <repo-private-mu> && cd ivas-bot
pip3 install -r requirements.txt
cp .env.example .env && nano .env
# biar auto-restart:
sudo tee /etc/systemd/system/ivas-bot.service <<EOF
[Unit]
Description=iVAS Telegram Bot
After=network.target
[Service]
WorkingDirectory=$PWD
ExecStart=/usr/bin/python3 bot.py
Restart=always
User=$USER
[Install]
WantedBy=multi-user.target
EOF
sudo systemctl enable --now ivas-bot
journalctl -u ivas-bot -f   # lihat log
```

## 🧪 Test

```bash
python test_bot.py
```

## 🔒 Catatan Keamanan

- **Jangan pernah** commit `.env` ke repo (lihat `.gitignore`).
- API key iVAS hanya tampil sekali saat dibuat — kalau hilang, regenerate di dashboard.
- Bot menolak semua pengguna selain `OWNER_IDS`.

## ❓ Troubleshooting

| Gejala | Solusi |
|---|---|
| `UNAUTHORIZED` | API key salah/dihapus — regenerate di dashboard iVAS |
| `API_DISABLED` | Aktifkan Developer API di profil akun iVAS |
| Bot tidak balas | Cek `OWNER_IDS` cocok dengan ID Telegram-mu (@userinfobot) |
| OTP tidak masuk grup | Bot harus jadi anggota grup & `/watch target` dijalankan **di grup** |
| Sering `RATE_LIMIT` | Naikkan `POLL_SECONDS` (mis. 90) — 60 sudah aman default |