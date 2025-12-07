#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
BÖLÜM 7 — 30 GÜNLÜK KARŞILAŞTIRMALI SİMÜLASYON

- Baseline (BÖLÜM 5) ve Akıllı Model (BÖLÜM 6)
- Aynı başlangıç dolulukları
- 30 gün simülasyon
- Günlük ve toplam istatistikler
"""

import json
import copy

# === DIŞ MODEL DOSYALARINI İÇE AKTARIYORUZ ===
from bolum5_baseline import baseline_one_day
from bolum6_akilli_model import akilli_one_day


WORLD_CONFIG_PATH = "world_config.json"
SCENARIO_CONFIG_PATH = "scenario_config.json"
DISTANCE_MATRIX_PATH = "distance_matrix.json"

SIM_DAYS = 30
KAMYON_KAPASITE = 25.0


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
# 2. BAŞLANGIÇ DOLULUKLARI
# ==============================

def init_current(scenario):
    return {
        cid: float(info["baslangic_doluluk_ton"])
        for cid, info in scenario.items()
    }


# ==============================
# 3. 30 GÜNLÜK SİMÜLASYON
# ==============================

def run_30_days():
    tesis, ciftlikler, scenario, distance_matrix = load_all()

    current_baseline = init_current(scenario)
    current_akilli = copy.deepcopy(current_baseline)

    log_baseline = []
    log_akilli = []

    print("\n=== 30 GÜNLÜK KARŞILAŞTIRMALI SİMÜLASYON BAŞLADI ===\n")

    for gun in range(1, SIM_DAYS + 1):
        print(f"\n------ GÜN {gun} ------")

        # ===== BASELINE =====
        rota_b, taken_b, km_b, ton_b, tasma_b, current_baseline = baseline_one_day(
            tesis,
            ciftlikler,
            scenario,
            current_baseline,
            distance_matrix,
            kamyon_kapasite_ton=KAMYON_KAPASITE
        )

        log_baseline.append({
            "gun": gun,
            "km": km_b,
            "ton": ton_b,
            "tasma": tasma_b
        })

        # ===== AKILLI =====
        rota_a, taken_a, km_a, ton_a, tasma_a, current_akilli = akilli_one_day(
            tesis,
            ciftlikler,
            scenario,
            current_akilli,
            distance_matrix,
            kamyon_kapasite_ton=KAMYON_KAPASITE
        )

        log_akilli.append({
            "gun": gun,
            "km": km_a,
            "ton": ton_a,
            "tasma": tasma_a
        })

        print(
            f"BASELINE → Ton: {ton_b:6.2f} | KM: {km_b:6.2f} | Taşma: {tasma_b:6.2f}"
        )
        print(
            f"AKILLI   → Ton: {ton_a:6.2f} | KM: {km_a:6.2f} | Taşma: {tasma_a:6.2f}"
        )

    return log_baseline, log_akilli


# ==============================
# 4. TOPLAM ÖZET HESAs
# ==============================

def summarize(logs):
    toplam_km = sum(x["km"] for x in logs)
    toplam_ton = sum(x["ton"] for x in logs)
    toplam_tasma = sum(x["tasma"] for x in logs)
    aktif_gun = sum(1 for x in logs if x["ton"] > 0)

    verim = toplam_ton / toplam_km if toplam_km > 0 else 0.0

    return toplam_km, toplam_ton, toplam_tasma, aktif_gun, verim


# ==============================
# 5. MAIN
# ==============================

if __name__ == "__main__":
    log_baseline, log_akilli = run_30_days()

    b_km, b_ton, b_tasma, b_aktif, b_verim = summarize(log_baseline)
    a_km, a_ton, a_tasma, a_aktif, a_verim = summarize(log_akilli)

    print("\n\n================= 30 GÜN SONU ÖZET =================\n")
    print("BASELINE MODEL:")
    print(f"Toplam KM       : {b_km:8.2f}")
    print(f"Toplam TON      : {b_ton:8.2f}")
    print(f"Toplam TAŞMA    : {b_tasma:8.2f}")
    print(f"Aktif Gün       : {b_aktif:8d}")
    print(f"Ton/KM Verimi   : {b_verim:8.4f}")

    print("\nAKILLI MODEL:")
    print(f"Toplam KM       : {a_km:8.2f}")
    print(f"Toplam TON      : {a_ton:8.2f}")
    print(f"Toplam TAŞMA    : {a_tasma:8.2f}")
    print(f"Aktif Gün       : {a_aktif:8d}")
    print(f"Ton/KM Verimi   : {a_verim:8.4f}")

    print("\n================= KARŞILAŞTIRMA =================\n")
    if a_verim > b_verim:
        print("✅ AKILLI MODEL TON/KM BAZINDA DAHA VERİMLİ")
    else:
        print("❌ BASELINE MODEL TON/KM BAZINDA DAHA VERİMLİ")

    if a_tasma < b_tasma:
        print("✅ AKILLI MODEL DAHA AZ TAŞMA ÜRETTİ")
    else:
        print("❌ BASELINE MODEL DAHA AZ TAŞMA ÜRETTİ")

    print("\n================= SİMÜLASYON BİTTİ =================")
