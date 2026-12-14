# SIBanjirSat — API + WebGIS (siap deploy Railway)

Self-contained. Satu container melayani API **dan** UI hasil build.

```
app.py              FastAPI: /api/*, /assets/*, UI statis
data/satelit/       manifest + preview patch Demak
data/dataset/       manifest + preview patch Jakarta & Sulawesi
assets/layers/      raster VV per wilayah (+ layer_bounds.json)
frontend_dist/      build React/Vite (sudah termasuk)
requirements.txt    fastapi, uvicorn[standard], rasterio, opentelemetry-api<1.46
Dockerfile          dipakai Railway
railway.json        healthcheck /api/health
Procfile            alternatif Nixpacks: `uvicorn app:app`
```

## Deploy Railway

1. Push folder ini sebagai root repo GitHub.
2. Railway → New Project → Deploy from GitHub repo. Dockerfile terdeteksi otomatis.
3. Variables (opsional):
   - `SIBANJIRSAT_ALLOWED_ORIGINS=https://domain-frontend` — daftar origin tambahan (dipisah koma).
   - `SIBANJIRSAT_ALLOWED_ORIGIN_REGEX` — override pola CORS. Default sudah mengizinkan semua
     `*.vercel.app` dan localhost, jadi deploy Vercel biasa tidak perlu variabel apa pun.
4. Setelah deploy, `https://<domain>/api/health` harus `{"status":"ok",...}`.

Tanpa variabel apa pun app langsung jalan; UI ada di `/`.

## Jalankan lokal

```bash
pip install -r requirements.txt
uvicorn app:app --host 127.0.0.1 --port 8000
# http://127.0.0.1:8000
```

## API

| Endpoint | Fungsi |
|---|---|
| `GET /api/health` | status layanan |
| `GET /api/regions` | wilayah + jumlah patch |
| `GET /api/summary?region=demak` | statistik wilayah |
| `GET /api/layers?region=demak` | raster + bounds |
| `GET /api/patches?region=demak&class=flooded&q=&limit=50&offset=0` | daftar patch |
| `GET /api/patches/{image_id}?region=demak` | detail patch |
| `GET /api/area-summary?region=demak&bounds=w,s,e,n` | statistik dalam kotak |
| `GET /api/compare` | perbandingan semua wilayah |
| `POST /api/analysis/recompute?region=demak` | hitung ulang statistik |
| `GET /api/export?region=demak&format=csv\|geojson` | unduh data |

Wilayah: `demak` (100 patch), `jakarta` (48), `sulawesi` (52).

## Catatan

- Label kelas semi-otomatis (ambang ΔVV), **belum diverifikasi lapangan**.
- Tidak ada database, autentikasi, atau penulisan berkas; API hanya membaca CSV/PNG statis.
- Basemap (OSM/Esri/CARTO) butuh internet; layer SAR tetap tampil tanpa internet.
- Total isi ~68 MB, tidak ada berkas > 20 MB (aman untuk GitHub).
