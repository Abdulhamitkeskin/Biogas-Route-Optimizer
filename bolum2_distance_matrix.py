#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
BÖLÜM 2 — MESAFE MATRİSİ (KALICI - YENİ MİMARİ)

- world_config.json okunur
- distance_matrix.json varsa tekrar hesaplanmaz
- Yoksa:
    ✅ Tesis → Çiftlik
    ✅ Çiftlik → Çiftlik
  tüm mesafeler hesaplanır ve kaydedilir

⚠️ ÖNEMLİ:
- "TESIS" gibi sabit key YOK
- Her şey GERÇEK ID üzerinden döner
- RL ve ortam sınıfı ile %100 uyumludur
"""

import json
import math
import os

WORLD_CONFIG_PATH = "world_config.json"
DISTANCE_MATRIX_PATH = "distance_matrix.json"


# ==============================
# HAVERSINE (KM)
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
# WORLD YÜKLE
# ==============================

def load_world():
    if not os.path.exists(WORLD_CONFIG_PATH):
        raise FileNotFoundError("world_config.json bulunamadı. Önce BÖLÜM 1 çalıştırılmalı.")

    with open(WORLD_CONFIG_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    return data["tesis"], data["ciftlikler"]


# ==============================
# MESAFE MATRİSİ OLUŞTUR (YENİ)
# ==============================

def build_distance_matrix(tesis, ciftlikler):
    matrix = {}

    tesis_id = tesis["id"]

    # --- TESİS SATIRI ---
    matrix[tesis_id] = {}
    matrix[tesis_id][tesis_id] = 0.0

    for c in ciftlikler:
        d = haversine_km(
            tesis["lat"], tesis["lon"],
            c["lat"], c["lon"]
        )
        matrix[tesis_id][c["id"]] = round(d, 4)

    # --- ÇİFTLİK SATIRLARI ---
    for c1 in ciftlikler:
        cid1 = c1["id"]
        matrix[cid1] = {}

        # Çiftlik → Tesis
        matrix[cid1][tesis_id] = matrix[tesis_id][cid1]

        for c2 in ciftlikler:
            cid2 = c2["id"]

            if cid1 == cid2:
                matrix[cid1][cid2] = 0.0
            else:
                d = haversine_km(
                    c1["lat"], c1["lon"],
                    c2["lat"], c2["lon"]
                )
                matrix[cid1][cid2] = round(d, 4)

    return matrix


# ==============================
# LOAD / BUILD KARARI
# ==============================

def load_or_build_distance_matrix():
    if os.path.exists(DISTANCE_MATRIX_PATH):
        print("[OK] Mevcut distance_matrix.json bulundu.")
        with open(DISTANCE_MATRIX_PATH, "r", encoding="utf-8") as f:
            return json.load(f)

    print("[INFO] distance_matrix.json bulunamadı, hesaplanıyor...")

    tesis, ciftlikler = load_world()
    matrix = build_distance_matrix(tesis, ciftlikler)

    with open(DISTANCE_MATRIX_PATH, "w", encoding="utf-8") as f:
        json.dump(matrix, f, ensure_ascii=False, indent=2)

    print("[OK] distance_matrix.json üretildi.")
    return matrix


# ==============================
# TEST BLOĞU
# ==============================

if __name__ == "__main__":
    print("\n=== BÖLÜM 2 TEST (YENİ MİMARİ) ===")

    tesis, ciftlikler = load_world()
    matrix = load_or_build_distance_matrix()

    tesis_id = tesis["id"]

    print("\n--- Tesis → Çiftlik ---")
    for c in ciftlikler:
        print(f"{c['id']:15s} : {matrix[tesis_id][c['id']]:6.2f} km")

    if len(ciftlikler) >= 2:
        c1 = ciftlikler[0]["id"]
        c2 = ciftlikler[1]["id"]
        print(f"\nKontrol: {c1} → {c2} = {matrix[c1][c2]:.2f} km")
