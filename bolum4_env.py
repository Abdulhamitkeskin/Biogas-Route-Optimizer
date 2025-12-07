#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
BÖLÜM 4 — ÇOK DURAKLI, GÜNLÜK RL ENV (KM LİMİTSİZ)

- Episode  = 1 Gün
- Step     = 1 Durak (1 çiftlik ziyareti)

Gün başında:
- Kamyon FULL kapasite ile başlar
- Çiftlik dolulukları bir önceki günden kaldığı yerden devam eder

Gün içinde:
- Agent, her step'te bir çiftlik seçer (ID)
- Seçilen çiftlikten, kamyonda yer olduğu kadar atık alınır
- Aynı gün aynı çiftliğe tekrar gitmeye çalışırsa ceza alır

Gün sonunda (done = True):
- Tüm çiftliklere günlük üretim eklenir
- Kapasite aşımı varsa taşma hesaplanır
- Taşma = ceza olarak ödülden düşülür
"""

import json
import os
import numpy as np

WORLD_CONFIG_PATH = "world_config.json"
SCENARIO_CONFIG_PATH = "scenario_config.json"


# ==============================
# VERİ YÜKLE
# ==============================

def load_world_and_scenario():
    if not os.path.exists(WORLD_CONFIG_PATH):
        raise FileNotFoundError("world_config.json bulunamadı. Önce BÖLÜM 1 çalışmalı.")

    if not os.path.exists(SCENARIO_CONFIG_PATH):
        raise FileNotFoundError("scenario_config.json bulunamadı. Önce BÖLÜM 3 çalışmalı.")

    with open(WORLD_CONFIG_PATH, "r", encoding="utf-8") as f:
        world = json.load(f)

    with open(SCENARIO_CONFIG_PATH, "r", encoding="utf-8") as f:
        scenario = json.load(f)

    return world["tesis"], world["ciftlikler"], scenario


# ==============================
# RL ORTAMI
# ==============================

class RotaMetanEnv:
    """
    Tek kamyon – çok çiftlik – çok duraklı günlük ortam
    """

    def __init__(self, kamyon_kapasite=25.0):
        self.tesis, self.ciftlikler, self.scenario = load_world_and_scenario()
        self.kamyon_kapasite = float(kamyon_kapasite)

        # Sabit sıra: state vektörü için kullanılacak çiftlik sırası
        self.ciftlik_ids = [c["id"] for c in self.ciftlikler]

        # Bir günde en fazla her çiftliğe 1 kez gidilsin
        self.max_steps_per_day = len(self.ciftlik_ids)

        # Simülasyon state'i
        self.day = 0
        self.current = None  # her çiftliğin o andaki doluluğu (ton)
        self.remaining_capacity = 0.0
        self.visited_today = set()
        self.steps_today = 0

        self.reset()

    # ==========================
    # RESET → YENİ GÜN
    # ==========================

    def reset(self):
        """Yeni bir gün başlatır."""
        self.day += 1

        # İlk gün: başlangıç dolulukları senaryodan alınır
        if self.current is None:
            self.current = {
                cid: float(v["baslangic_doluluk_ton"])
                for cid, v in self.scenario.items()
            }

        # Kamyon her gün FULL kapasite ile başlar
        self.remaining_capacity = self.kamyon_kapasite

        # Gün içi kontrol değişkenleri
        self.visited_today = set()
        self.steps_today = 0

        return self._get_state()

    # ==========================
    # STATE
    # ==========================

    def _get_state(self):
        """
        State vektörü:
        [ciftlik1_doluluk, ciftlik2_doluluk, ..., ciftlikN_doluluk, kalan_kapasite]
        """
        doluluklar = [self.current[cid] for cid in self.ciftlik_ids]
        return np.array(doluluklar + [self.remaining_capacity], dtype=np.float32)

    # ==========================
    # STEP → 1 DURAK
    # ==========================

    def step(self, action_cid):
        """
        action_cid = gidilen çiftliğin ID'si (string)
        """

        if action_cid not in self.ciftlik_ids:
            raise ValueError(f"Geçersiz action_cid: {action_cid}")

        reward = 0.0
        overflow_today = 0.0

        # Aynı gün aynı çiftliğe tekrar gitme cezası
        if action_cid in self.visited_today:
            self.steps_today += 1
            reward -= 5.0
            done = self._check_done()
            next_state = self._get_state()

            return next_state, reward, done, {
                "taken": 0.0,
                "overflow": 0.0,
                "remaining_capacity": self.remaining_capacity,
                "warning": "Tekrar ziyaret"
            }

        self.visited_today.add(action_cid)
        self.steps_today += 1

        # === 1) ALIM ===
        available = self.current[action_cid]
        taken = min(available, self.remaining_capacity)

        self.current[action_cid] -= taken
        self.remaining_capacity -= taken

        # Topladığın ton = pozitif ödül
        reward += taken

        # === DONE KARARI (GÜN BİTTİ Mİ?) ===
        done = self._check_done()

        # === GÜN SONU FİZİK ===
        if done:
            for cid, info in self.scenario.items():
                kapasite = float(info["kapasite_ton"])
                artis = float(info["gunluk_artis_ton"])

                self.current[cid] += artis

                if self.current[cid] > kapasite:
                    tasan = self.current[cid] - kapasite
                    self.current[cid] = kapasite
                    overflow_today += tasan

            # Taşma cezası
            reward -= overflow_today * 2.0

        next_state = self._get_state()

        info = {
            "taken": taken,
            "overflow": overflow_today,
            "remaining_capacity": self.remaining_capacity,
            "steps_today": self.steps_today,
            "day": self.day
        }

        return next_state, reward, done, info

    # ==========================
    # DONE ŞARTI
    # ==========================

    def _check_done(self):
        """
        Günün bitiş şartı:
        - Kamyon kapasitesinin neredeyse dolması (≤ 0.1 ton boşluk)
        VEYA
        - Maksimum durak sayısına ulaşmak (her çiftliğe 1 kez gitmiş olmak)
        """
        if self.remaining_capacity <= 0.1:
            return True

        if self.steps_today >= self.max_steps_per_day:
            return True

        return False


# ==============================
# TEST BLOĞU
# ==============================

if __name__ == "__main__":
    env = RotaMetanEnv(kamyon_kapasite=25.0)
    state = env.reset()

    print("\n--- GÜNLÜK ROTA TESTİ ---")

    for step_idx in range(20):
        action = env.ciftlik_ids[step_idx % len(env.ciftlik_ids)]
        next_state, reward, done, info = env.step(action)

        print(
            f"Durak {step_idx+1:2d} | "
            f"Aksiyon={action} | "
            f"Alınan={info['taken']:5.2f} | "
            f"Kalan Kapasite={info['remaining_capacity']:5.2f} | "
            f"Ödül={reward:6.2f} | "
            f"Adım={info['steps_today']} | Gün={info['day']}"
        )

        if done:
            print(f"✅ Gün bitti | Toplam taşma={info['overflow']:.2f} ton")
            break
