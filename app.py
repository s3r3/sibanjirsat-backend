"""SIBanjirSat API — region selector for validated preview datasets."""
from __future__ import annotations

import csv
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

HERE = Path(__file__).resolve().parent
ROOT = HERE / "data"
DEMAK_MANIFEST = ROOT / "satelit/manifest.csv"
DATASET = ROOT / "dataset"
LAYER_DIR = HERE / "assets/layers"
BOUNDS_FILE = HERE / "layer_bounds.json"
FRONTEND_DIST = HERE / "frontend_dist"

CLASSES = ("flooded", "partially_flooded", "non_flooded")
CLASS_COLORS = {
    "flooded": "#d64545",
    "partially_flooded": "#d98a2b",
    "non_flooded": "#2f8f5b",
}
REGIONS: dict[str, dict[str, Any]] = {
    "demak": {
        "label": "Demak–Grobogan–Kudus–Pati",
        "province": "Demak",
        "layers": [("demak-vv", "VV Demak 15 Mar 2024", 0.55)],
        "center": [-7.05, 110.4],
    },
    "jakarta": {
        "label": "Jakarta",
        "province": "Jakarta",
        "layers": [
            ("jakarta-before", "VV Jakarta 27 Nov 2025", 0.5),
            ("jakarta-after", "VV Jakarta 09 Des 2025", 0.5),
        ],
        "center": [-6.2, 106.85],
    },
    "sulawesi": {
        "label": "Sulawesi Selatan",
        "province": "South Sulawesi",
        "layers": [("sulawesi-before", "VV Sulawesi 20 Nov 2025", 0.55)],
        "center": [-7.6, 121.5],
    },
}

app = FastAPI(title="SIBanjirSat API", version="2.1.0")
# Origin frontend. Tambahkan domain Vercel saat deploy, mis.:
#   SIBANJIRSAT_ALLOWED_ORIGINS=https://sibanjirsat.vercel.app
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "SIBANJIRSAT_ALLOWED_ORIGINS",
        "http://127.0.0.1:5173,http://localhost:5173,http://127.0.0.1:8000,http://localhost:8000",
    ).split(",")
    if origin.strip()
]
# Domain Vercel (production, preview, git-*) selalu berakhiran .vercel.app dan
# berubah tiap deploy preview, jadi dicocokkan lewat regex, bukan daftar tetap.
ALLOWED_ORIGIN_REGEX = os.environ.get(
    "SIBANJIRSAT_ALLOWED_ORIGIN_REGEX",
    r"https://([a-z0-9-]+\.)*vercel\.app|http://(127\.0\.0\.1|localhost)(:\d+)?",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=ALLOWED_ORIGIN_REGEX,
    allow_methods=["*"],
    allow_headers=["*"],
)

for mount, directory in (
    ("/assets/regions", LAYER_DIR),
    ("/assets/patches", ROOT / "satelit"),
    ("/assets/dataset", DATASET),
):
    if directory.exists():
        app.mount(mount, StaticFiles(directory=directory), name=mount.strip("/").replace("/", "-"))


def _region(region: str) -> dict[str, Any]:
    if region not in REGIONS:
        raise HTTPException(400, f"region harus salah satu: {', '.join(REGIONS)}")
    return REGIONS[region]


def _read_rows(region: str) -> list[dict[str, Any]]:
    cfg = _region(region)
    if region == "demak":
        source = DEMAK_MANIFEST
        root_url = "/assets/patches"
    else:
        source = DATASET / "manifest.csv"
        root_url = "/assets/dataset"

    with source.open(newline="", encoding="utf-8") as handle:
        raw = list(csv.DictReader(handle))
    if region != "demak":
        raw = [row for row in raw if row.get("province") == cfg["province"]]

    rows = []
    for row in raw:
        image_id = row["image_id"]
        rows.append({
            "image_id": image_id,
            "province": cfg["province"],
            "col": int(float(row.get("col", image_id.rsplit("_", 2)[-1]))),
            "row": int(float(row.get("row", image_id.rsplit("_", 2)[-2]))),
            "longitude": float(row["longitude"]),
            "latitude": float(row["latitude"]),
            "flood_status": row["flood_status"],
            "new_flood_frac": float(row["new_flood_frac"]),
            "darkening_db": float(row["darkening_db"]),
            "water_threshold_db": float(row["water_threshold_db"]),
            "optical_available": row.get("optical_available", "").lower() == "true",
            "images": {
                "before": f"{root_url}/{row['before_png']}",
                "after": f"{root_url}/{row['after_png']}",
                "change": f"{root_url}/{row['change_png']}",
                "grayscale": f"{root_url}/{row['grayscale_png']}",
                "optical": (f"{root_url}/{row['optical_png']}"
                            if row.get("optical_available", "").lower() == "true" else None),
            },
        })
    return rows


def _summary(region: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    classes = {name: 0 for name in CLASSES}
    darkening = {name: [] for name in CLASSES}
    fractions = {name: [] for name in CLASSES}
    for row in rows:
        label = row["flood_status"]
        if label in classes:
            classes[label] += 1
            darkening[label].append(row["darkening_db"])
            fractions[label].append(row["new_flood_frac"])
    mean_dvv = {k: (round(sum(v) / len(v), 2) if v else None) for k, v in darkening.items()}
    mean_frac = {k: (round(sum(v) / len(v), 3) if v else None) for k, v in fractions.items()}
    thresholds = sorted({round(row["water_threshold_db"], 2) for row in rows})
    return {
        "region": region,
        "dataset": REGIONS[region]["label"],
        "total": len(rows),
        "classes": classes,
        "class_colors": CLASS_COLORS,
        "mean_darkening_db": mean_dvv,
        "mean_new_flood_frac": mean_frac,
        "metric_rows": len(rows),
        "water_threshold_db": thresholds[0] if len(thresholds) == 1 else thresholds,
        "rows": len(rows),
        "label_status": "semi-otomatis; belum diverifikasi lapangan",
        "classification_method": {
            "sensor": "Sentinel-1 VV",
            "delta_db_rule": "VV_before - VV_after > 3 dB = new flood; < -3 dB = drained",
            "patch_frac_rule": ">=0.35 flooded; >=0.10 partially_flooded; <0.03 non_flooded (Demak)",
        },
    }


def _load_bounds() -> dict[str, list[list[float]]]:
    if not BOUNDS_FILE.exists():
        return {}
    return json.loads(BOUNDS_FILE.read_text(encoding="utf-8"))


def _layers(region: str) -> list[dict[str, Any]]:
    bounds = _load_bounds()
    result = []
    for layer_id, name, opacity in REGIONS[region]["layers"]:
        file = LAYER_DIR / f"{layer_id}.png"
        if not file.exists():
            continue
        result.append({
            "id": layer_id,
            "name": name,
            "url": f"/assets/regions/{file.name}",
            "bounds": bounds.get(layer_id),
            "opacity": opacity,
            "kind": "raster",
        })
    return result


@app.get("/api/regions")
def regions() -> list[dict[str, Any]]:
    result = []
    for key, cfg in REGIONS.items():
        rows = _read_rows(key)
        result.append({
            "id": key,
            "label": cfg["label"],
            "center": cfg["center"],
            "total": len(rows),
            "classes": {name: sum(1 for row in rows if row["flood_status"] == name)
                        for name in CLASSES},
        })
    return result


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "regions": list(REGIONS)}


@app.get("/api/summary")
def summary(region: str = Query("demak")) -> dict[str, Any]:
    return _summary(region, _read_rows(region))


@app.get("/api/layers")
def layers(region: str = Query("demak")) -> list[dict[str, Any]]:
    _region(region)
    return _layers(region)


def _filter_rows(region: str, class_name: str | None, q: str | None,
                 min_dvv: float | None, max_dvv: float | None,
                 bounds: str | None = None) -> list[dict[str, Any]]:
    rows = _read_rows(region)
    if class_name:
        if class_name not in CLASSES:
            raise HTTPException(400, "class harus flooded, partially_flooded, atau non_flooded")
        rows = [row for row in rows if row["flood_status"] == class_name]
    if q:
        needle = q.lower()
        rows = [row for row in rows if needle in row["image_id"].lower()]
    if min_dvv is not None:
        rows = [row for row in rows if row["darkening_db"] >= min_dvv]
    if max_dvv is not None:
        rows = [row for row in rows if row["darkening_db"] <= max_dvv]
    if bounds:
        try:
            west, south, east, north = [float(value) for value in bounds.split(",")]
        except (ValueError, TypeError):
            raise HTTPException(400, "bounds harus west,south,east,north")
        rows = [row for row in rows if west <= row["longitude"] <= east
                and south <= row["latitude"] <= north]
    return rows


@app.get("/api/patches")
def patches(
    region: str = Query("demak"),
    class_name: str | None = Query(None, alias="class"),
    q: str | None = None,
    min_dvv: float | None = None,
    max_dvv: float | None = None,
    bounds: str | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    rows = _filter_rows(region, class_name, q, min_dvv, max_dvv, bounds)
    return {"total": len(rows), "offset": offset, "limit": limit,
            "items": rows[offset:offset + limit]}


@app.get("/api/area-summary")
def area_summary(
    region: str = Query("demak"),
    bounds: str = Query(...),
    class_name: str | None = Query(None, alias="class"),
    q: str | None = None,
    min_dvv: float | None = None,
    max_dvv: float | None = None,
) -> dict[str, Any]:
    rows = _filter_rows(region, class_name, q, min_dvv, max_dvv, bounds)
    result = _summary(region, rows)
    dvv = [row["darkening_db"] for row in rows if row["darkening_db"] is not None]
    result["mean_darkening_db_overall"] = round(sum(dvv) / len(dvv), 2) if dvv else None
    return result


@app.get("/api/patches/{image_id}")
def patch_detail(image_id: str, region: str = Query("demak")) -> dict[str, Any]:
    for row in _read_rows(region):
        if row["image_id"] == image_id:
            return row
    raise HTTPException(404, "patch tidak ditemukan")


@app.get("/api/compare")
def compare_regions() -> list[dict[str, Any]]:
    result = []
    for region_id in REGIONS:
        rows = _read_rows(region_id)
        result.append(_summary(region_id, rows))
    return result


@app.post("/api/analysis/recompute")
def recompute(region: str = Query("demak")) -> dict[str, Any]:
    return _summary(region, _read_rows(region))


@app.get("/api/export")
def export(
    region: str = Query("demak"),
    fmt: str = Query("csv", alias="format"),
    class_name: str | None = Query(None, alias="class"),
    q: str | None = None,
    min_dvv: float | None = None,
    max_dvv: float | None = None,
    bounds: str | None = None,
) -> Response:
    rows = _filter_rows(region, class_name, q, min_dvv, max_dvv, bounds)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    fields = ["image_id", "province", "latitude", "longitude", "flood_status",
              "darkening_db", "new_flood_frac", "water_threshold_db"]
    if fmt == "csv":
        import io
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        return Response(buffer.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="sibanjirsat-{region}-{stamp}.csv"'})
    if fmt == "geojson":
        features = [{
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [row["longitude"], row["latitude"]]},
            "properties": {key: row[key] for key in fields if key not in ("latitude", "longitude")},
        } for row in rows]
        return Response(json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False),
                        media_type="application/geo+json",
                        headers={"Content-Disposition": f'attachment; filename="sibanjirsat-{region}-{stamp}.geojson"'})
    raise HTTPException(400, "format harus csv atau geojson")


if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
else:
    @app.get("/")
    def root() -> dict[str, str]:
        return {"app": "SIBanjirSat", "hint": "jalankan npm run build di sibanjirsat/frontend"}
