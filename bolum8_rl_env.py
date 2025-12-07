#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
BÖLÜM 8 V2 — YENİDEN YAZILMIŞ RL ORTAMI
(14 GÜNLÜK EPİSODE, ENERJİ KAYBI, PROAKTIF TAŞMA, DETAYLI STATE)

Temel Değişiklikler:
1. Episode = 14 gün (365 yerine)
2. Enerji kaybı: Günlük %5 değer azalması
3. Proaktif taşma uyarısı: %85 dolulukta ceza
4. State: Konum, yaşlanma, zaman bilgisi eklendi
5. Aynı günde aynı çiftliğe 2. kez gitme engellendi
6. Dinamik dönüş: Kamyon dolu veya mantıklı seçenek kalmayınca otomatik
7. Dengeli ekonomi: 1 ton = 100 TL, 1 km = 10 TL
8. STOP kaldırıldı: Max adım veya kapasite dolunca otomatik dönüş
"""

import json
import os
import numpy as np

WORLD_CONFIG_PATH = "world_config.json"
SCENARIO_CONFIG_PATH = "scenario_config.json"
DISTANCE_MATRIX_PATH = "distance_matrix.json"


# =========================
# YARDIMCILAR
# =========================

def _load_world_scenario_distance():
    """Dünya, senaryo ve mesafe matrisini yükler."""
    if not os.path.exists(WORLD_CONFIG_PATH):
        raise FileNotFoundError("world_config.json yok.")
    if not os.path.exists(SCENARIO_CONFIG_PATH):
        raise FileNotFoundError("scenario_config.json yok.")
    if not os.path.exists(DISTANCE_MATRIX_PATH):
        raise FileNotFoundError("distance_matrix.json yok.")

    with open(WORLD_CONFIG_PATH, "r", encoding="utf-8") as f:
        world = json.load(f)
    with open(SCENARIO_CONFIG_PATH, "r", encoding="utf-8") as f:
        scenario = json.load(f)
    with open(DISTANCE_MATRIX_PATH, "r", encoding="utf-8") as f:
        dist_matrix = json.load(f)

    return world["tesis"], world["ciftlikler"], scenario, dist_matrix


def _apply_daily_production_and_overflow(current, scenario):
    """
    Günlük üretim eklenir, kapasite aşımı taşma olarak döner.
    """
    overflow = 0.0
    for cid, info in scenario.items():
        kapasite = float(info["kapasite_ton"])
        artis = float(info["gunluk_artis_ton"])
        current[cid] += artis

        if current[cid] > kapasite:
            tasan = current[cid] - kapasite
            current[cid] = kapasite
            overflow += tasan

    return current, overflow


# =========================
# YENİ RL ORTAMI
# =========================

class RotaMetanRLEnvV2:
    """
    14 günlük episode, enerji kaybı modellemeli, proaktif taşma uyarılı env.
    """

    def __init__(
        self,
        # Ekonomik parametreler (mesafe analizine göre optimize edildi)
        kamyon_kapasite_ton: float = 25.0,
        birim_enerji_tl: float = 100.0,      # 1 ton = 100 TL
        km_maliyet_tl: float = 10.0,         # 1 km = 10 TL
        overflow_ceza_tl: float = 800.0,     # Taşan ton başına
        enerji_kayip_orani: float = 0.05,    # Günlük %5 kayıp
        
        # Taşma erken uyarı sistemi
        tasma_risk_esigi: float = 0.85,      # %85 dolulukta uyar
        tasma_risk_cezasi: float = 50.0,     # Uyarı cezası
        
        # Zaman parametreleri
        max_adim_per_gun: int = 10,
        episode_days: int = 14,
        
        # Minimum oran (çok boş çiftliğe gitme)
        min_oran: float = 0.30,
        min_oran_cezasi: float = 30.0,
    ):
        # Dünya bilgisi
        (
            self.tesis,
            self.ciftlikler,
            self.scenario,
            self.dist_matrix,
        ) = _load_world_scenario_distance()

        # Parametreler
        self.kamyon_kapasite = kamyon_kapasite_ton
        self.birim_enerji_tl = birim_enerji_tl
        self.km_maliyet_tl = km_maliyet_tl
        self.overflow_ceza_tl = overflow_ceza_tl
        self.enerji_kayip_orani = enerji_kayip_orani
        self.tasma_risk_esigi = tasma_risk_esigi
        self.tasma_risk_cezasi = tasma_risk_cezasi
        self.max_adim_per_gun = max_adim_per_gun
        self.episode_days = episode_days
        self.min_oran = min_oran
        self.min_oran_cezasi = min_oran_cezasi

        # Çiftlik mapping
        self.ciftlik_ids = [c["id"] for c in self.ciftlikler]
        self.num_farms = len(self.ciftlik_ids)
        self.tesis_id = self.tesis["id"]

        # Action space: 0..num_farms-1 (sadece çiftlikler, STOP yok)
        self.action_size = self.num_farms

        # State boyutu hesabı:
        # Her çiftlik için: [doluluk_oran, yaslanma_oran, tasma_riski] = 3
        # Kamyon: [dolu_oran] = 1
        # Konum: [one_hot] = num_farms + 1 (9 çiftlik + 1 tesis = 10)
        # Zaman: [gun_oran, adim_oran] = 2
        # Ziyaret: [c1_ziyaret, ..., cN_ziyaret] = num_farms
        self.state_dim = (
            self.num_farms * 3 +  # çiftlik bilgileri
            1 +                    # kamyon
            (self.num_farms + 1) + # konum one-hot
            2 +                    # zaman
            self.num_farms         # ziyaret flags
        )

        # Episode sayaçları
        self.global_episode = 0
        self.gun_in_episode = 0

        # Durum değişkenleri
        self.current = None              # {cid: ton}
        self.farm_age = None             # {cid: kaç gündür bekliyor}
        self.remaining_capacity = None
        self.current_node = None
        self.visited_today = None
        self.adim = 0
        self.collected_today = 0.0
        self.total_overflow = 0.0        # Episode boyunca toplam taşma

    # =========================
    # GÜN BAŞI RESET
    # =========================
    def _reset_daily_state(self):
        """Yeni güne geçişte kamyon ve günlük sayaçlar sıfırlanır."""
        self.remaining_capacity = self.kamyon_kapasite
        self.current_node = self.tesis_id
        self.visited_today = set()
        self.adim = 0
        self.collected_today = 0.0

    # =========================
    # STATE OLUŞTURMA
    # =========================
    def _get_state(self):
        """
        Detaylı state vektörü:
        
        [
            # Her çiftlik için (9 × 3 = 27)
            c1_doluluk_oran, c1_yaslanma_oran, c1_tasma_riski,
            ...
            
            # Kamyon (1)
            kamyon_dolu_oran,
            
            # Konum one-hot (10: 9 çiftlik + 1 tesis)
            konum_one_hot[0], ..., konum_one_hot[9],
            
            # Zaman (2)
            gun_oran,    # gun_in_episode / episode_days
            adim_oran,   # adim / max_adim_per_gun
            
            # Ziyaret flags (9)
            c1_ziyaret, ..., c9_ziyaret
        ]
        """
        state = []

        # 1) Çiftlik bilgileri
        for cid in self.ciftlik_ids:
            dol = self.current[cid]
            kapasite = float(self.scenario[cid]["kapasite_ton"])
            
            # Doluluk oranı
            doluluk_oran = dol / kapasite if kapasite > 0 else 0.0
            
            # Yaşlanma oranı (0-1 arası normalize, max 14 gün)
            yaslanma_oran = min(self.farm_age[cid] / 14.0, 1.0)
            
            # Taşma riski (1'e yaklaşıyorsa risk yüksek)
            tasma_riski = max(0.0, (doluluk_oran - self.tasma_risk_esigi) / (1.0 - self.tasma_risk_esigi))
            
            state.extend([doluluk_oran, yaslanma_oran, tasma_riski])

        # 2) Kamyon durumu
        kamyon_oran = self.remaining_capacity / self.kamyon_kapasite
        state.append(kamyon_oran)

        # 3) Konum one-hot
        konum_one_hot = [0.0] * (self.num_farms + 1)
        if self.current_node == self.tesis_id:
            konum_one_hot[-1] = 1.0  # Tesis son index
        else:
            idx = self.ciftlik_ids.index(self.current_node)
            konum_one_hot[idx] = 1.0
        state.extend(konum_one_hot)

        # 4) Zaman bilgisi
        gun_oran = self.gun_in_episode / self.episode_days
        adim_oran = self.adim / self.max_adim_per_gun
        state.extend([gun_oran, adim_oran])

        # 5) Ziyaret flags
        ziyaret_flags = [1.0 if cid in self.visited_today else 0.0 for cid in self.ciftlik_ids]
        state.extend(ziyaret_flags)

        return np.array(state, dtype=np.float32)

    # =========================
    # EPISODE BAŞI RESET
    # =========================
    def reset(self):
        """
        Her episode başında çağrılır (14 günlük episode).
        """
        self.global_episode += 1
        self.gun_in_episode = 1

        # Doluluklar başlangıç değerlerine çekilir
        self.current = {
            cid: float(info["baslangic_doluluk_ton"])
            for cid, info in self.scenario.items()
        }

        # Yaşlanma sayaçları (her çiftlik 0 günden başlar)
        self.farm_age = {cid: 0 for cid in self.ciftlik_ids}

        # Günlük state reset
        self._reset_daily_state()
        
        # Episode bazlı sayaçlar
        self.total_overflow = 0.0

        return self._get_state()

    # =========================
    # ENERJİ KAYBI HESABI
    # =========================
    def _calculate_energy_loss(self, cid):
        """
        Çiftlikteki biyoatığın yaşlanmasına göre değer kaybını hesaplar.
        
        Formül: kayıp = mevcut_ton × yaş_günü × kayıp_oranı × birim_enerji
        
        Örnek: 3 gün bekleyen 2 ton biyoatık:
               kayıp = 2 × 3 × 0.05 × 100 = 30 TL
        """
        mevcut_ton = self.current[cid]
        yas = self.farm_age[cid]
        kayip = mevcut_ton * yas * self.enerji_kayip_orani * self.birim_enerji_tl
        return kayip

    # =========================
    # GÜN SONU İŞLEMLERİ
    # =========================
    def _end_of_day(self, reward_so_far: float):
        """
        Gün bitişinde:
        1. Günlük üretim eklenir
        2. Taşma hesaplanır ve ceza uygulanır
        3. Yaşlanma sayaçları artırılır
        4. Episode bitmiş mi kontrol edilir
        5. Yeni güne geçilir veya episode sonu
        """
        # Üretim ve taşma
        self.current, overflow_ton = _apply_daily_production_and_overflow(
            self.current, self.scenario
        )
        self.total_overflow += overflow_ton
        
        # Taşma cezası
        reward = reward_so_far - overflow_ton * self.overflow_ceza_tl

        # Yaşlanma (her çiftliğin bekletme süresi +1)
        for cid in self.ciftlik_ids:
            if self.current[cid] > 0.1:  # Boş değilse yaşlan
                self.farm_age[cid] += 1

        # Episode kontrolü
        if self.gun_in_episode >= self.episode_days:
            done = True
        else:
            self.gun_in_episode += 1
            self._reset_daily_state()
            done = False

        return reward, done, overflow_ton

    # =========================
    # MANTIKLI SEÇenek VAR MI?
    # =========================
    def _has_viable_options(self):
        """
        Kamyonda yer varsa ve gidilebilecek mantıklı çiftlik varsa True.
        
        Mantıklı = (doluluk >= min_oran) VE (bugün ziyaret edilmemiş)
        """
        if self.remaining_capacity < 0.5:  # Kamyon neredeyse dolu
            return False

        for cid in self.ciftlik_ids:
            if cid in self.visited_today:
                continue
            
            dol = self.current[cid]
            kapasite = float(self.scenario[cid]["kapasite_ton"])
            if kapasite <= 0:
                continue
            
            oran = dol / kapasite
            if oran >= self.min_oran and dol > 0.5:
                return True

        return False

    # =========================
    # STEP
    # =========================
    def step(self, action: int):
        """
        Action: 0..num_farms-1 (çiftlik index)
        
        STOP aksiyonu YOK. Otomatik dönüş koşulları:
        1. Kamyon dolu (remaining < 0.5 ton)
        2. Max adım aşıldı
        3. Mantıklı seçenek kalmadı
        """
        done = False
        reward = 0.0

        # Geçersiz aksiyon kontrolü
        if action < 0 or action >= self.action_size:
            return self._get_state(), -500.0, True, {"error": "invalid_action"}

        # =========================
        # ÇİFTLİK ZİYARETİ
        # =========================
        cid = self.ciftlik_ids[action]
        self.adim += 1

        # AYNI GÜNE 2. KEZ GİTME ENGELİ
        if cid in self.visited_today:
            # Büyük ceza: hem km kaybı hem de zaman kaybı
            km_ceza = self.dist_matrix[self.current_node][cid] * self.km_maliyet_tl
            reward -= (km_ceza * 3 + 200)  # Üçlü km cezası + sabit ceza
            
            # Yine de git (fiziksel olarak), ama alacak bir şey yok
            km = self.dist_matrix[self.current_node][cid]
            reward -= km * self.km_maliyet_tl
            self.current_node = cid
            
            # Gün bitişi kontrolü
            auto_return = (
                self.remaining_capacity < 0.5 or 
                self.adim >= self.max_adim_per_gun or
                not self._has_viable_options()
            )
            
            if auto_return:
                km_back = self.dist_matrix[self.current_node][self.tesis_id]
                reward -= km_back * self.km_maliyet_tl
                reward, done, overflow_ton = self._end_of_day(reward)
            else:
                overflow_ton = 0.0
            
            info = {
                "cid": cid,
                "alinan_ton": 0.0,
                "km": km,
                "error": "duplicate_visit",
                "overflow_ton": overflow_ton,
                "episode_day": self.gun_in_episode,
            }
            return self._get_state(), reward, done, info

        # Normal ziyaret
        self.visited_today.add(cid)

        # Mesafe
        km = self.dist_matrix[self.current_node][cid]
        if km < 1e-3:
            km = 1e-3

        # Çiftlik bilgileri
        mevcut_doluluk = self.current[cid]
        kapasite = float(self.scenario[cid]["kapasite_ton"])
        oran = mevcut_doluluk / kapasite if kapasite > 0 else 0.0

        # PROAKTIF TAŞMA UYARISI
        if oran >= self.tasma_risk_esigi:
            reward -= self.tasma_risk_cezasi

        # ÇOK BOŞ ÇİFTLİK CEZASI
        if oran < self.min_oran:
            reward -= self.min_oran_cezasi

        # Alınacak ton
        alinacak = min(mevcut_doluluk, self.remaining_capacity)

        # ENERJİ KAYBI CEZASI (yaşlanma)
        enerji_kaybi = self._calculate_energy_loss(cid)
        
        # EKONOMİK HESAP
        # Gelir: Alınan tonun değeri
        enerji_degeri = alinacak * self.birim_enerji_tl
        
        # Gider: Yol masrafı
        km_maliyeti = km * self.km_maliyet_tl
        
        # Net reward
        reward += enerji_degeri - km_maliyeti - enerji_kaybi

        # Durumu güncelle
        self.current[cid] -= alinacak
        self.remaining_capacity -= alinacak
        self.current_node = cid
        self.collected_today += alinacak
        
        # Topladıktan sonra yaşlanma sıfırlanır
        if alinacak > 0:
            self.farm_age[cid] = 0

        # OTOMATIK DÖNÜŞ KONTROLÜ
        auto_return = (
            self.remaining_capacity < 0.5 or 
            self.adim >= self.max_adim_per_gun or
            not self._has_viable_options()
        )

        if auto_return:
            # Tesise dönüş
            if self.current_node != self.tesis_id:
                km_back = self.dist_matrix[self.current_node][self.tesis_id]
                reward -= km_back * self.km_maliyet_tl
            else:
                km_back = 0.0

            # Gün sonu işlemleri
            reward, done, overflow_ton = self._end_of_day(reward)
        else:
            km_back = 0.0
            overflow_ton = 0.0

        next_state = self._get_state()
        info = {
            "cid": cid,
            "alinan_ton": alinacak,
            "km": km,
            "km_back": km_back,
            "overflow_ton": overflow_ton,
            "remaining_capacity": self.remaining_capacity,
            "adim": self.adim,
            "collected_today": self.collected_today,
            "episode_day": self.gun_in_episode,
            "enerji_kaybi": enerji_kaybi,
            "auto_return": auto_return,
        }

        return next_state, reward, done, info


# =========================
# HIZLI TEST
# =========================

if __name__ == "__main__":
    print("=" * 60)
    print("BÖLÜM 8 V2 - YENİ RL ORTAMI TEST")
    print("=" * 60)
    
    env = RotaMetanRLEnvV2(episode_days=14)
    
    print(f"\n✓ Env oluşturuldu:")
    print(f"  - Episode uzunluğu: {env.episode_days} gün")
    print(f"  - State boyutu: {env.state_dim}")
    print(f"  - Action boyutu: {env.action_size}")
    print(f"  - Çiftlik sayısı: {env.num_farms}")
    
    s = env.reset()
    print(f"\n✓ Reset yapıldı, state shape: {s.shape}")
    
    done = False
    toplam_odul = 0.0
    toplam_ton = 0.0
    toplam_km = 0.0
    gun_sayisi = 0
    
    step_count = 0
    max_steps = 500  # Sonsuz döngü engelleme
    
    print("\n" + "=" * 60)
    print("TEST EPISODE BAŞLADI (Rastgele aksiyonlar)")
    print("=" * 60)
    
    while not done and step_count < max_steps:
        # Rastgele aksiyon seç
        action = np.random.randint(0, env.action_size)
        s, r, done, info = env.step(action)
        
        toplam_odul += r
        step_count += 1
        
        if "alinan_ton" in info:
            toplam_ton += info["alinan_ton"]
            toplam_km += info["km"]
            
            if info.get("km_back", 0) > 0:
                toplam_km += info["km_back"]
                gun_sayisi = info["episode_day"]
                print(f"\nGün {gun_sayisi} bitti - Toplanan: {info['collected_today']:.2f} ton")
    
    print("\n" + "=" * 60)
    print("TEST SONUÇLARI")
    print("=" * 60)
    print(f"Tamamlanan gün sayısı : {gun_sayisi}")
    print(f"Toplam step           : {step_count}")
    print(f"Toplam ödül           : {toplam_odul:.2f} TL")
    print(f"Toplam toplanan ton   : {toplam_ton:.2f} ton")
    print(f"Toplam gidilen km     : {toplam_km:.2f} km")
    print(f"Ton/KM oranı          : {(toplam_ton/toplam_km) if toplam_km > 0 else 0:.3f}")
    print(f"Episode taşma         : {env.total_overflow:.2f} ton")
    print("=" * 60)
    
    if done:
        print("\n✓ Episode başarıyla tamamlandı!")
    else:
        print("\n⚠ Max step limitine ulaşıldı (sonsuz döngü koruması)")


#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
BÖLÜM 9 V2 — YENİ RL EĞİTİMİ (PPO Benzeri Policy Gradient)

Değişiklikler:
1. Yeni env'i kullanır (14 günlük, enerji kayıplı)
2. Daha büyük network (state boyutu 49)
3. Advantage normalizasyonu
4. Gradient clipping
5. Daha detaylı logging (günlük bazda)
6. Checkpoint sistemi
"""

import os
import json
import torch
import torch.nn as nn
import torch.optim as optim
import numpy as np
from datetime import datetime

from bolum8_rl_env import RotaMetanRLEnvV2


# =========================
# POLICY NETWORK (Daha Derin)
# =========================

class PolicyNet(nn.Module):
    """
    State boyutu artık 49, daha derin network gerekli.
    """
    def __init__(self, state_dim: int, action_dim: int):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(state_dim, 128),
            nn.ReLU(),
            nn.Linear(128, 128),
            nn.ReLU(),
            nn.Linear(128, 64),
            nn.ReLU(),
            nn.Linear(64, action_dim)
        )

    def forward(self, x):
        return self.net(x)  # logits


# =========================
# GÜNLÜK İSTATİSTİK SINIFI
# =========================

class DailyStats:
    """Her gün için istatistikleri tutar."""
    def __init__(self):
        self.reward = 0.0
        self.ton = 0.0
        self.km = 0.0
        self.overflow = 0.0
        self.energy_loss = 0.0
        self.visits = []
        self.steps = 0

    def to_dict(self):
        return {
            "reward": round(self.reward, 2),
            "ton": round(self.ton, 2),
            "km": round(self.km, 2),
            "ton_per_km": round(self.ton / self.km, 4) if self.km > 0 else 0.0,
            "overflow": round(self.overflow, 2),
            "energy_loss": round(self.energy_loss, 2),
            "visits": self.visits,
            "steps": self.steps,
        }


# =========================
# EPISODE İSTATİSTİK SINIFI
# =========================

class EpisodeStats:
    """Bir episode boyunca günlük istatistikleri toplar."""
    def __init__(self, episode_num: int, episode_days: int):
        self.episode_num = episode_num
        self.episode_days = episode_days
        self.daily_stats = [DailyStats() for _ in range(episode_days)]
        self.current_day = 0
        
        self.total_reward = 0.0
        self.total_ton = 0.0
        self.total_km = 0.0
        self.total_overflow = 0.0
        self.total_energy_loss = 0.0

    def update_step(self, info: dict, reward: float):
        """Her step'te güncellenir."""
        day_idx = info["episode_day"] - 1  # 1-indexed to 0-indexed
        
        if day_idx >= len(self.daily_stats):
            return  # Güvenlik
        
        daily = self.daily_stats[day_idx]
        daily.reward += reward
        daily.steps += 1
        
        if "alinan_ton" in info:
            daily.ton += info["alinan_ton"]
            daily.km += info["km"]
            
            if info.get("km_back", 0) > 0:
                daily.km += info["km_back"]
            
            if "cid" in info and info.get("error") != "duplicate_visit":
                daily.visits.append(info["cid"])
        
        if "overflow_ton" in info:
            daily.overflow += info["overflow_ton"]
        
        if "enerji_kaybi" in info:
            daily.energy_loss += info["enerji_kaybi"]

    def finalize(self):
        """Episode bitince toplam istatistikleri hesapla."""
        for daily in self.daily_stats:
            self.total_reward += daily.reward
            self.total_ton += daily.ton
            self.total_km += daily.km
            self.total_overflow += daily.overflow
            self.total_energy_loss += daily.energy_loss

    def save_to_file(self, log_dir: str):
        """Detaylı log dosyası oluştur."""
        ep_dir = os.path.join(log_dir, f"episode_{self.episode_num:04d}")
        os.makedirs(ep_dir, exist_ok=True)
        
        # Günlük detaylar
        daily_path = os.path.join(ep_dir, "daily_stats.json")
        daily_data = {
            f"day_{i+1}": self.daily_stats[i].to_dict() 
            for i in range(self.episode_days)
        }
        with open(daily_path, "w", encoding="utf-8") as f:
            json.dump(daily_data, f, indent=2, ensure_ascii=False)
        
        # Episode özeti
        summary_path = os.path.join(ep_dir, "episode_summary.txt")
        with open(summary_path, "w", encoding="utf-8") as f:
            f.write(f"Episode {self.episode_num} - {self.episode_days} Gün\n")
            f.write("=" * 60 + "\n\n")
            f.write(f"Toplam Ödül       : {self.total_reward:12,.2f} TL\n")
            f.write(f"Toplam Ton        : {self.total_ton:12,.2f} ton\n")
            f.write(f"Toplam KM         : {self.total_km:12,.2f} km\n")
            f.write(f"Ton/KM Oranı      : {self.total_ton/self.total_km if self.total_km > 0 else 0:12,.4f}\n")
            f.write(f"Toplam Taşma      : {self.total_overflow:12,.2f} ton\n")
            f.write(f"Enerji Kaybı      : {self.total_energy_loss:12,.2f} TL\n\n")
            
            f.write("Günlük Detaylar:\n")
            f.write("-" * 60 + "\n")
            for i, daily in enumerate(self.daily_stats, 1):
                d = daily.to_dict()
                f.write(f"Gün {i:2d}: Ödül={d['reward']:8,.0f} | Ton={d['ton']:5.1f} | "
                       f"KM={d['km']:6.1f} | Ziyaret={len(d['visits'])}\n")


# =========================
# TRAIN FONKSİYONU
# =========================

def train_policy_gradient(
    num_episodes: int = 2000,
    gamma: float = 0.99,
    print_every: int = 25,
    save_every: int = 100,
    entropy_coeff: float = 0.01,       # Daha yüksek exploration
    lr: float = 1e-4,                   # Daha düşük lr (stabil)
    episode_days: int = 14,
    max_grad_norm: float = 0.5,        # Gradient clipping
):
    # Timestamp
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    # Log klasörü
    log_dir = os.path.join("logs", f"run_{timestamp}")
    os.makedirs(log_dir, exist_ok=True)
    
    # Checkpoint klasörü
    checkpoint_dir = os.path.join(log_dir, "checkpoints")
    os.makedirs(checkpoint_dir, exist_ok=True)
    
    # ENV
    env = RotaMetanRLEnvV2(episode_days=episode_days)
    
    state_dim = env.state_dim  # 49
    action_dim = env.action_size  # 9
    
    print("=" * 70)
    print(f"TRAİN BAŞLIYOR - {timestamp}")
    print("=" * 70)
    print(f"State boyutu    : {state_dim}")
    print(f"Action boyutu   : {action_dim}")
    print(f"Episode uzunluğu: {episode_days} gün")
    print(f"Toplam episode  : {num_episodes}")
    print(f"Learning rate   : {lr}")
    print(f"Entropy coeff   : {entropy_coeff}")
    print(f"Gamma           : {gamma}")
    print("=" * 70 + "\n")
    
    # Network
    policy = PolicyNet(state_dim, action_dim)
    optimizer = optim.Adam(policy.parameters(), lr=lr)
    
    # Özet log dosyası
    summary_path = os.path.join(log_dir, "training_summary.txt")
    csv_path = os.path.join(log_dir, "metrics.csv")
    
    # CSV başlık
    with open(csv_path, "w", encoding="utf-8") as f:
        f.write("episode,total_reward,total_ton,total_km,ton_per_km,total_overflow,avg_daily_reward\n")
    
    # En iyi model takibi
    best_reward = float("-inf")
    best_episode = 0
    
    # =========================
    # ANA EĞİTİM DÖNGÜSÜ
    # =========================
    for episode in range(1, num_episodes + 1):
        state = env.reset()
        
        # Episode istatistikleri
        ep_stats = EpisodeStats(episode, episode_days)
        
        # RL kayıtları
        log_probs = []
        rewards = []
        entropies = []
        
        done = False
        step_count = 0
        max_steps = episode_days * 15  # Güvenlik sınırı
        
        # =========================
        # EPISODE İÇİ DÖNGÜ
        # =========================
        while not done and step_count < max_steps:
            s_tensor = torch.from_numpy(state).float().unsqueeze(0)
            logits = policy(s_tensor)
            
            probs = torch.softmax(logits, dim=-1)
            dist = torch.distributions.Categorical(probs)
            
            action = dist.sample()
            log_prob = dist.log_prob(action)
            entropy = dist.entropy()
            
            action_int = int(action.item())
            next_state, reward, done, info = env.step(action_int)
            
            log_probs.append(log_prob)
            rewards.append(reward)
            entropies.append(entropy)
            
            # İstatistik güncelle
            ep_stats.update_step(info, reward)
            
            state = next_state
            step_count += 1
        
        # =========================
        # RETURN HESAPLAMA (ADVANTAGE)
        # =========================
        G = 0.0
        returns = []
        for r in reversed(rewards):
            G = r + gamma * G
            returns.insert(0, G)
        
        returns = torch.tensor(returns, dtype=torch.float32)
        
        # Normalizasyon (daha stabil öğrenme)
        if len(returns) > 1:
            returns = (returns - returns.mean()) / (returns.std() + 1e-8)
        
        log_probs_tensor = torch.stack(log_probs)
        entropies_tensor = torch.stack(entropies)
        
        # =========================
        # LOSS HESAPLAMA
        # =========================
        pg_loss = -(log_probs_tensor * returns).mean()
        entropy_loss = -entropy_coeff * entropies_tensor.mean()
        
        loss = pg_loss + entropy_loss
        
        # =========================
        # BACKPROP + GRADIENT CLIPPING
        # =========================
        optimizer.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(policy.parameters(), max_grad_norm)
        optimizer.step()
        
        # =========================
        # EPISODE İSTATİSTİKLERİ
        # =========================
        ep_stats.finalize()
        
        # En iyi model kontrolü
        if ep_stats.total_reward > best_reward:
            best_reward = ep_stats.total_reward
            best_episode = episode
            torch.save(policy.state_dict(), os.path.join(checkpoint_dir, "best_policy.pt"))
        
        # =========================
        # LOGGING
        # =========================
        ton_per_km = ep_stats.total_ton / ep_stats.total_km if ep_stats.total_km > 0 else 0.0
        avg_daily_reward = ep_stats.total_reward / episode_days
        
        line = (
            f"[Ep {episode:4d}] "
            f"Ödül={ep_stats.total_reward:10,.0f} | "
            f"Ton={ep_stats.total_ton:6.1f} | "
            f"KM={ep_stats.total_km:7.1f} | "
            f"T/K={ton_per_km:5.3f} | "
            f"Taşma={ep_stats.total_overflow:5.1f}"
        )
        
        # Terminal çıktısı
        if episode % print_every == 0 or episode == 1:
            print(line)
        
        # CSV kayıt
        with open(csv_path, "a", encoding="utf-8") as f:
            f.write(f"{episode},{ep_stats.total_reward:.2f},{ep_stats.total_ton:.2f},"
                   f"{ep_stats.total_km:.2f},{ton_per_km:.4f},{ep_stats.total_overflow:.2f},"
                   f"{avg_daily_reward:.2f}\n")
        
        # Özet log
        with open(summary_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        
        # Detaylı episode log
        if episode % 50 == 0 or episode <= 10:  # İlk 10 + her 50'de bir
            ep_stats.save_to_file(log_dir)
        
        # =========================
        # CHECKPOINT KAYDETME
        # =========================
        if episode % save_every == 0:
            checkpoint_path = os.path.join(checkpoint_dir, f"policy_ep{episode:04d}.pt")
            torch.save({
                'episode': episode,
                'model_state_dict': policy.state_dict(),
                'optimizer_state_dict': optimizer.state_dict(),
                'best_reward': best_reward,
            }, checkpoint_path)
            print(f"  → Checkpoint kaydedildi: {checkpoint_path}")
    
    # =========================
    # EĞİTİM BİTİŞİ
    # =========================
    final_path = os.path.join(checkpoint_dir, "final_policy.pt")
    torch.save(policy.state_dict(), final_path)
    
    print("\n" + "=" * 70)
    print("EĞİTİM TAMAMLANDI")
    print("=" * 70)
    print(f"En iyi ödül     : {best_reward:,.2f} TL (Episode {best_episode})")
    print(f"Final model     : {final_path}")
    print(f"Best model      : {os.path.join(checkpoint_dir, 'best_policy.pt')}")
    print(f"Loglar          : {log_dir}")
    print(f"Metrikler (CSV) : {csv_path}")
    print("=" * 70 + "\n")


# =========================
# MAIN
# =========================

if __name__ == "__main__":
    train_policy_gradient(
        num_episodes=2000,
        gamma=0.99,
        print_every=25,
        save_every=100,
        entropy_coeff=0.01,
        lr=1e-4,
        episode_days=14,
        max_grad_norm=0.5,
    )
