#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
BÖLÜM 5 — GERÇEK BASELINE MODEL (RL İLE BİREBİR ADİL, SAF %70 KURALI)

- Sadece %70 ve üzeri dolulukta olan çiftliklere gider
- En yakından başlar
- Kamyon dolana kadar çoklu durak yapar
- Eğer %70 üstü çiftlik YOKSA → kamyon O GÜN ÇIKMAZ
- Gün sonu: üretim + taşma hesaplanır
- distance_matrix.json kullanılır (BÖLÜM 2 ile aynı dünya)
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
    if not os.path.exists(WORLD_CONFIG_PATH):
        raise FileNotFoundError("world_config.json yok")

    if not os.path.exists(SCENARIO_CONFIG_PATH):
        raise FileNotFoundError("scenario_config.json yok")

    if not os.path.exists(DISTANCE_MATRIX_PATH):
        raise FileNotFoundError("distance_matrix.json yok (BÖLÜM 2 çalışmalı)")

    with open(WORLD_CONFIG_PATH, "r", encoding="utf-8") as f:
        world = json.load(f)

    with open(SCENARIO_CONFIG_PATH, "r", encoding="utf-8") as f:
        scenario = json.load(f)

    with open(DISTANCE_MATRIX_PATH, "r", encoding="utf-8") as f:
        distance_matrix = json.load(f)

    return world["tesis"], world["ciftlikler"], scenario, distance_matrix


# ==============================
# 2. GÜN SONU FİZİK (BÖLÜM 4 İLE AYNI MANTIK)
# ==============================

def apply_daily_production_and_overflow(current, scenario):
    """
    Gün sonunda her çiftliğe günlük üretimi ekler,
    kapasiteyi aşan kısmı taşma olarak sayar.
    """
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
# 3. BASELINE GÜNLÜK ROTA (SAF %70)
# ==============================

def baseline_one_day(
    tesis,
    ciftlikler,
    scenario,
    current_fillings,
    distance_matrix,
    kamyon_kapasite_ton=25.0
):
    """
    Tek gün için klasik modelin rotasını ve etkisini hesaplar.

    ÇIKTI:
        rota           : [tesis_id, ..., tesis_id]
        today_taken    : {cid: alınan_ton}
        toplam_km      : float
        toplam_ton     : float
        overflow_today : float
        current_fillings (gün sonu doluluklar)
    """

    today_taken = {}
    rota = [tesis["id"]]

    kapasite_kalan = kamyon_kapasite_ton
    toplam_km = 0.0
    toplam_ton = 0.0

    # === SADECE %70 VE ÜZERİ DOLU ÇİFTLİKLER ADAY ===
    adaylar = []

    for c in ciftlikler:
        cid = c["id"]
        doluluk = float(current_fillings[cid])
        kapasite = float(scenario[cid]["kapasite_ton"])

        oran = doluluk / kapasite

        if oran >= 0.70:
            dist = distance_matrix[tesis["id"]][cid]
            adaylar.append((cid, dist, doluluk))

    # === HİÇ %70 ÜSTÜ YOKSA: O GÜN ÇIKMIYOR ===
    if not adaylar:
        current_fillings, overflow_today = apply_daily_production_and_overflow(
            current_fillings, scenario
        )

        rota = [tesis["id"], tesis["id"]]  # yerinden çıkmadı, geri döndü gibi
        return (
            rota,
            today_taken,
            0.0,          # toplam_km
            0.0,          # toplam_ton
            overflow_today,
            current_fillings
        )

    # === EN YAKIN %70+ ÇİFTLİKTEN BAŞLA ===
    adaylar.sort(key=lambda x: x[1])  # mesafeye göre sırala

    mevcut_konum = tesis["id"]

    for cid, _, doluluk in adaylar:
        if kapasite_kalan <= 0:
            break

        alinacak = min(doluluk, kapasite_kalan)
        if alinacak <= 0:
            continue

        today_taken[cid] = round(alinacak, 4)
        kapasite_kalan -= alinacak
        toplam_ton += alinacak

        # KM: mevcut konum → cid
        km = distance_matrix[mevcut_konum][cid]
        toplam_km += km

        rota.append(cid)
        mevcut_konum = cid

        # Çiftlikten alınanı düş
        current_fillings[cid] -= alinacak

    # === TESİSE GERİ DÖN ===
    if mevcut_konum != tesis["id"]:
        toplam_km += distance_matrix[mevcut_konum][tesis["id"]]
        rota.append(tesis["id"])

    # === GÜN SONU ÜRETİM + TAŞMA ===
    current_fillings, overflow_today = apply_daily_production_and_overflow(
        current_fillings, scenario
    )

    return (
        rota,
        today_taken,
        round(toplam_km, 4),
        round(toplam_ton, 4),
        overflow_today,
        current_fillings
    )


# ==============================
# 4. TEST
# ==============================

if __name__ == "__main__":
    print("\n=== BÖLÜM 5 TEST — GERÇEK BASELINE (SAF %70) ===")

    tesis, ciftlikler, scenario, distance_matrix = load_all()

    # başlangıç dolulukları
    current = {
        cid: float(info["baslangic_doluluk_ton"])
        for cid, info in scenario.items()
    }

    rota, today_taken, toplam_km, toplam_ton, tasma, current = baseline_one_day(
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
        print("Bugün %70 üzeri çiftlik yok → kamyon çıkmadı.")
    else:
        for k, v in today_taken.items():
            print(f"{k} -> {v:.2f} ton")

    print(f"\nTOPLAM KM   : {toplam_km:.2f}")
    print(f"TOPLAM TON  : {toplam_ton:.2f}")
    print(f"TAŞMA       : {tasma:.2f}")
