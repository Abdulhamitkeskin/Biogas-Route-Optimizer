#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
BÖLÜM 6 — AKILLI MODEL (FİZİKSEL DOĞRU & BASELINE İLE ADİL)

- Çok duraklı
- Gün içinde doluluk GERÇEKTEN azalır
- Gün sonunda üretim + taşma uygulanır
- distance_matrix.json kullanılır
- %30 altı dolu çiftliklere GİTMEZ (gürültüyü engeller)
"""

import json
import os


WORLD_CONFIG_PATH = "world_config.json"
SCENARIO_CONFIG_PATH = "scenario_config.json"
DISTANCE_MATRIX_PATH = "distance_matrix.json"


# ==============================
# 1. VERİ YÜKLE
# ==============================

def load_all():
    with open(WORLD_CONFIG_PATH, "r", encoding="utf-8") as f:
        world = json.load(f)

    with open(SCENARIO_CONFIG_PATH, "r", encoding="utf-8") as f:
        scenario = json.load(f)

    with open(DISTANCE_MATRIX_PATH, "r", encoding="utf-8") as f:
        distance_matrix = json.load(f)

    return world["tesis"], world["ciftlikler"], scenario, distance_matrix


# ==============================
# 2. GÜN SONU FİZİK (BASELINE İLE AYNI)
# ==============================

def apply_daily_production_and_overflow(current, scenario):
    overflow_today = 0.0

    for cid, info in scenario.items():
        kapasite = float(info["kapasite_ton"])
        artis = float(info["gunluk_artis_ton"])

        current[cid] += artis

        if current[cid] > kapasite:
            tasan = current[cid] - kapasite
            current[cid] = kapasite
            overflow_today += tasan

    return current, round(overflow_today, 4)


# ==============================
# 3. AKILLI MODEL — TEK GÜN
# ==============================

def akilli_one_day(
    tesis,
    ciftlikler,
    scenario,
    current,
    distance_matrix,
    kamyon_kapasite_ton=25.0,
    birim_enerji_tl=300.0,
    km_maliyet_tl=60.0,
    lambda_gelecek=1.0,
    min_oran=0.40
):

    rota = [tesis["id"]]
    today_taken = {}
    toplam_km = 0.0
    toplam_ton = 0.0
    kapasite_kalan = kamyon_kapasite_ton
    mevcut_konum = tesis["id"]

    while kapasite_kalan > 0:
        en_iyi = None

        for cid, info in scenario.items():
            doluluk = current[cid]
            kapasite = float(info["kapasite_ton"])
            artis = float(info["gunluk_artis_ton"])

            oran = doluluk / kapasite
            if oran < min_oran:
                continue

            alinabilir = min(doluluk, kapasite_kalan)
            if alinabilir <= 0:
                continue

            mesafe = distance_matrix[mevcut_konum][cid]

            value_now = alinabilir * birim_enerji_tl
            overflow_if_skip = max(0, (doluluk + artis) - kapasite)
            value_future = overflow_if_skip * birim_enerji_tl * lambda_gelecek
            cost = mesafe * km_maliyet_tl

            skor = (value_now + value_future) - cost

            if en_iyi is None or skor > en_iyi["skor"]:
                en_iyi = {
                    "cid": cid,
                    "alinacak": alinabilir,
                    "mesafe": mesafe,
                    "skor": skor
                }

        if en_iyi is None or en_iyi["skor"] <= 0:
            break

        cid = en_iyi["cid"]
        alinacak = en_iyi["alinacak"]

        rota.append(cid)
        toplam_km += en_iyi["mesafe"]
        toplam_ton += alinacak
        kapasite_kalan -= alinacak
        current[cid] -= alinacak   # ✅ KRİTİK DÜZELTME

        today_taken[cid] = round(today_taken.get(cid, 0) + alinacak, 4)
        mevcut_konum = cid

    # === TESİSE DÖN ===
    toplam_km += distance_matrix[mevcut_konum][tesis["id"]]
    rota.append(tesis["id"])

    # === GÜN SONU ===
    current, overflow_today = apply_daily_production_and_overflow(current, scenario)

    return (
        rota,
        today_taken,
        round(toplam_km, 4),
        round(toplam_ton, 4),
        overflow_today,
        current
    )


# ==============================
# 4. TEST
# ==============================

if __name__ == "__main__":
    print("\n=== BÖLÜM 6 TEST — AKILLI MODEL (DÜZELTİLMİŞ) ===")

    tesis, ciftlikler, scenario, distance_matrix = load_all()

    current = {
        cid: float(info["baslangic_doluluk_ton"])
        for cid, info in scenario.items()
    }

    rota, today_taken, toplam_km, toplam_ton, tasma, current = akilli_one_day(
        tesis,
        ciftlikler,
        scenario,
        current,
        distance_matrix,
        kamyon_kapasite_ton=25.0
    )

    print("\nROTA:", rota)

    print("\nBUGÜN ALINAN:")
    if not today_taken:
        print("Bugün uygun çiftlik yok.")
    else:
        for k, v in today_taken.items():
            print(f"{k} -> {v:.2f} ton")

    print(f"\nTOPLAM KM   : {toplam_km:.2f}")
    print(f"TOPLAM TON  : {toplam_ton:.2f}")
    print(f"TAŞMA       : {tasma:.2f}")
