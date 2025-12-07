#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
BÖLÜM 3 — SENARYO OLUŞTURMA (YENİ MİMARİ - STABİL)

- Tek kamyon için fiziksel olarak mümkün bir dünya üretir
- Günlük üretim kamyon kapasitesinden düşük tutulur
- RL için STABİL ve tekrar edilebilir senaryo sağlar
"""

import json
import os
import random

WORLD_CONFIG_PATH = "world_config.json"
SCENARIO_CONFIG_PATH = "scenario_config.json"

# ==============================
# SİSTEM PARAMETRELERİ (YENİ - ÇOK DURAKLIYA UYUMLU)
# ==============================

KAMYON_KAPASITESI_TON = 25.0

# Kamyonu zorlayacak ama taşmaya zorlamayacak seviye
TARGET_DAILY_PRODUCTION_TON = 0.92 * KAMYON_KAPASITESI_TON   # ≈ 23 ton/gün

# Çiftlikler arası küçük farklar olsun
DAILY_VARIATION_RATIO = 0.10

# Fiziksel kapasite aralığı
MIN_KAPASITE_TON = 25.0
MAX_KAPASITE_TON = 45.0

# 🔴 KRİTİK DÜZELTME: TEK DURAĞI ENGELLEYEN BAŞLANGIÇ
MIN_START_RATIO = 0.08
MAX_START_RATIO = 0.22

# 🔴 KRİTİK DÜZELTME: AGRESİF ÜRETİMİ ENGELLER
MIN_DOLUM_GUN = 28.0

# Tekrar edilebilirlik (RL şart)
RANDOM_SEED = 42
random.seed(RANDOM_SEED)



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
# SENARYO ÜRET
# ==============================

def generate_scenario(ciftlikler):
    scenario = {}

    n = len(ciftlikler)
    if n == 0:
        raise ValueError("Hiç çiftlik yok.")

    base_daily = TARGET_DAILY_PRODUCTION_TON / n
    total_daily_check = 0.0

    for c in ciftlikler:
        cid = c["id"]

        kapasite = random.uniform(MIN_KAPASITE_TON, MAX_KAPASITE_TON)

        factor = random.uniform(
            1.0 - DAILY_VARIATION_RATIO,
            1.0 + DAILY_VARIATION_RATIO
        )
        gunluk_artis = base_daily * factor

        max_gunluk_artis = kapasite / MIN_DOLUM_GUN
        if gunluk_artis > max_gunluk_artis:
            gunluk_artis = max_gunluk_artis

        dolum_gun = kapasite / gunluk_artis if gunluk_artis > 0 else 0.0

        baslangic_yuzde = random.uniform(MIN_START_RATIO, MAX_START_RATIO)
        baslangic_doluluk = kapasite * baslangic_yuzde

        total_daily_check += gunluk_artis

        scenario[cid] = {
            "kapasite_ton": round(kapasite, 2),
            "gunluk_artis_ton": round(gunluk_artis, 3),
            "baslangic_doluluk_ton": round(baslangic_doluluk, 2),
            "tahmini_dolum_suresi_gun": round(dolum_gun, 1)
        }

    print(f"[OK] Toplam günlük üretim ≈ {total_daily_check:.2f} ton/gün")
    print(f"[OK] Kamyon kapasitesi = {KAMYON_KAPASITESI_TON:.2f} ton")

    return scenario


# ==============================
# LOAD / BUILD
# ==============================

def load_or_build_scenario(ciftlikler):
    if os.path.exists(SCENARIO_CONFIG_PATH):
        print("[OK] Mevcut scenario_config.json bulundu.")
        with open(SCENARIO_CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)

    print("[INFO] Yeni senaryo üretiliyor...")

    scenario = generate_scenario(ciftlikler)

    with open(SCENARIO_CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(scenario, f, ensure_ascii=False, indent=2)

    print("[OK] scenario_config.json üretildi.")
    return scenario


# ==============================
# TEST
# ==============================

if __name__ == "__main__":
    print("\n=== BÖLÜM 3 TEST (STABİL SİSTEM) ===")

    tesis, ciftlikler = load_world()
    scenario = load_or_build_scenario(ciftlikler)

    print("\n--- Çiftlik Senaryosu ---")
    for cid, v in scenario.items():
        print(
            f"{cid:15s} | "
            f"Kapasite={v['kapasite_ton']:6.1f} | "
            f"Günlük={v['gunluk_artis_ton']:5.2f} | "
            f"Başlangıç={v['baslangic_doluluk_ton']:6.1f} | "
            f"Dolum≈{v['tahmini_dolum_suresi_gun']:5.1f} gün"
        )
