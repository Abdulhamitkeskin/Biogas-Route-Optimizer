#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
BÖLÜM 1 — Manisa Bölgesi GAERÇEK Dünya (OSM)

- 1 adet biyogaz tesisi
- 9 adet yakın çiftlik
- Veriler world_config.json içine yazılır
- world_map.html üzerinde:
    ✅ Tesis
    ✅ Çiftlikler
    ✅ Tesis → Çiftlik bağlantıları
    ✅ Çiftlik → Çiftlik bağlantıları çizilir
"""

import json
import math
import time
from dataclasses import dataclass
from typing import List, Dict, Any
import os
import requests
import folium


# ==============================
# KONFİGÜRASYON
# ==============================

BBOX = (38.0, 27.0, 39.0, 28.5)

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.nchc.org.tw/api/interpreter"
]

MAX_FARM_DISTANCE_KM = 40.0
MAX_FARMS = 9

WORLD_CONFIG_PATH = "world_config.json"
WORLD_MAP_HTML = "world_map.html"


# ==============================
# VERİ MODELİ
# ==============================

@dataclass
class OsmPoint:
    id: str
    name: str
    lat: float
    lon: float
    tags: Dict[str, Any]


# ==============================
# MESAFE HESABI
# ==============================

def haversine_km(lat1, lon1, lat2, lon2):
    R = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = (math.sin(dphi / 2) ** 2 +
         math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2)
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c


# ==============================
# OVERPASS SORGUSU
# ==============================

def overpass_query(query, retries=2, pause_sec=8):
    for url in OVERPASS_URLS:
        for attempt in range(1, retries + 1):
            try:
                print(f"[Overpass] Sunucu: {url}")
                resp = requests.post(url, data={"data": query}, timeout=120)
                resp.raise_for_status()
                return resp.json()
            except Exception as e:
                print(f"[Overpass] Hata ({attempt}/{retries}) -> {e}")
                time.sleep(pause_sec)

    raise RuntimeError("Tüm Overpass sunucuları başarısız.")


def extract_points_from_overpass(data):
    points: List[OsmPoint] = []

    for el in data.get("elements", []):
        tags = el.get("tags", {}) or {}
        name = tags.get("name", f"OSM_{el.get('id')}")

        if el["type"] == "node":
            lat, lon = el.get("lat"), el.get("lon")
        else:
            center = el.get("center")
            if not center:
                continue
            lat, lon = center.get("lat"), center.get("lon")

        if lat is None or lon is None:
            continue

        points.append(
            OsmPoint(
                id=str(el.get("id")),
                name=name,
                lat=lat,
                lon=lon,
                tags=tags
            )
        )

    return points


# ==============================
# OSM'DEN TESİS ve ÇİFTLİK ÇEK
# ==============================

def fetch_biogas_plants():
    lat_min, lon_min, lat_max, lon_max = BBOX

    query = f"""
    [out:json][timeout:120];
    (
      node["power"="plant"]["plant:source"="biogas"]({lat_min},{lon_min},{lat_max},{lon_max});
      way["power"="plant"]["plant:source"="biogas"]({lat_min},{lon_min},{lat_max},{lon_max});
      relation["power"="plant"]["plant:source"="biogas"]({lat_min},{lon_min},{lat_max},{lon_max});
    );
    out center;
    """

    print("[INFO] Biyogaz tesisleri çekiliyor...")
    data = overpass_query(query)
    plants = extract_points_from_overpass(data)

    if not plants:
        raise ValueError("Manisa bandında biyogaz tesisi bulunamadı.")

    return plants


def fetch_farms():
    lat_min, lon_min, lat_max, lon_max = BBOX

    query = f"""
    [out:json][timeout:120];
    (
      node["landuse"="farmyard"]({lat_min},{lon_min},{lat_max},{lon_max});
      way["landuse"="farmyard"]({lat_min},{lon_min},{lat_max},{lon_max});
      relation["landuse"="farmyard"]({lat_min},{lon_min},{lat_max},{lon_max});

      node["farm"="livestock"]({lat_min},{lon_min},{lat_max},{lon_max});
      way["farm"="livestock"]({lat_min},{lon_min},{lat_max},{lon_max});
      relation["farm"="livestock"]({lat_min},{lon_min},{lat_max},{lon_max});
    );
    out center;
    """

    print("[INFO] Çiftlikler çekiliyor...")
    data = overpass_query(query)
    return extract_points_from_overpass(data)


def select_nearby_farms(plant: OsmPoint, farms: List[OsmPoint]):
    enriched = []

    for f in farms:
        dist = haversine_km(plant.lat, plant.lon, f.lat, f.lon)
        if dist <= MAX_FARM_DISTANCE_KM:
            enriched.append((f, dist))

    enriched.sort(key=lambda x: x[1])
    selected = enriched[:MAX_FARMS]

    if len(selected) < MAX_FARMS:
        raise RuntimeError("Yeterli yakın çiftlik bulunamadı.")

    result = []
    for f, d in selected:
        result.append({
            "id": f.id,
            "name": f.name,
            "lat": f.lat,
            "lon": f.lon,
            "distance_km_to_plant": d
        })

    return result


# ==============================
# JSON ve HARİTA ÜRETİMİ
# ==============================

def save_world_config(plant: OsmPoint, farms: List[Dict[str, Any]]):
    data = {
        "tesis": {
            "id": plant.id,
            "name": plant.name,
            "lat": plant.lat,
            "lon": plant.lon
        },
        "ciftlikler": farms
    }

    with open(WORLD_CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print("[OK] world_config.json üretildi.")


def draw_world_map(plant: OsmPoint, farms: List[Dict[str, Any]]):
    m = folium.Map(location=[plant.lat, plant.lon], zoom_start=9)

    # TESİS
    folium.Marker(
        [plant.lat, plant.lon],
        popup=f"Tesis: {plant.name}",
        icon=folium.Icon(color="blue", icon="industry", prefix="fa")
    ).add_to(m)

    # ÇİFTLİKLER + TESİS → ÇİFTLİK
    for f in farms:
        folium.Marker(
            [f["lat"], f["lon"]],
            popup=f["name"],
            icon=folium.Icon(color="green", icon="home", prefix="fa")
        ).add_to(m)

        folium.PolyLine(
            [[plant.lat, plant.lon], [f["lat"], f["lon"]]],
            color="blue",
            weight=2,
            opacity=0.7
        ).add_to(m)

    # ÇİFTLİK → ÇİFTLİK
    for i in range(len(farms)):
        for j in range(i + 1, len(farms)):
            f1, f2 = farms[i], farms[j]

            folium.PolyLine(
                [[f1["lat"], f1["lon"]], [f2["lat"], f2["lon"]]],
                color="gray",
                weight=1,
                opacity=0.5
            ).add_to(m)

    m.save(WORLD_MAP_HTML)
    print("[OK] world_map.html çizildi.")


# ==============================
# ANA AKIŞ
# ==============================

def main():
    print("=== BÖLÜM 1 ÇALIŞIYOR ===")

    if os.path.exists(WORLD_CONFIG_PATH):
        print("[OK] Mevcut world_config.json bulundu, OSM'ye çıkılmıyor.")

        with open(WORLD_CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)

        plant_raw = data["tesis"]
        farms = data["ciftlikler"]

        plant = OsmPoint(
            id=plant_raw["id"],
            name=plant_raw["name"],
            lat=plant_raw["lat"],
            lon=plant_raw["lon"],
            tags={}
        )

        draw_world_map(plant, farms)
        print("=== MEVCUT DÜNYA YÜKLENDİ ===")
        return

    plants = fetch_biogas_plants()
    chosen = plants[0]

    farms_all = fetch_farms()
    nearby_farms = select_nearby_farms(chosen, farms_all)

    save_world_config(chosen, nearby_farms)
    draw_world_map(chosen, nearby_farms)

    print("=== YENİ DÜNYA OLUŞTURULDU ===")


if __name__ == "__main__":
    main()
