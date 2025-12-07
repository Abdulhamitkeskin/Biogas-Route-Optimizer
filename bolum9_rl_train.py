#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
BÖLÜM 9 — Geliştirilmiş Pekiştirmeli Öğrenme Eğitimi (PPO)

Bu modül, `bolum8_rl_env.RotaMetanRLEnv` ortamı üzerinde Proximal Policy
Optimization (PPO) algoritmasını uygular. PPO, klasik policy gradient
yöntemlerine göre daha kararlı ve verimli öğrenme sağlar. Eğitim sırasında
aktör ve eleştirmen (policy ve value) başlıkları aynı ağdan beslendiği için
hem politika hem de değer fonksiyonu birlikte öğrenilir.

Eğitim tamamlandığında eğitilmiş model parametreleri `ppo_policy.pt`
dosyasına kaydedilir ve her epizod için temel performans metrikleri (ödül,
toplanan ton, gidilen kilometre ve ton/km oranı) terminale yazdırılır.
"""

import os
import json
import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim
from typing import List, Tuple

from bolum8_rl_env import RotaMetanRLEnv

class ActorCritic(nn.Module):
    """Paylaşılan taban ağı üzerinden politika (aktör) ve değer (eleştirmen) başlıkları."""
    def __init__(self, state_dim: int, action_dim: int) -> None:
        super().__init__()
        self.base = nn.Sequential(
            nn.Linear(state_dim, 128),
            nn.ReLU(),
            nn.Linear(128, 128),
            nn.ReLU(),
        )
        self.policy_head = nn.Linear(128, action_dim)
        self.value_head  = nn.Linear(128, 1)

    def forward(self, x: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor]:
        base_out = self.base(x)
        logits   = self.policy_head(base_out)
        value    = self.value_head(base_out).squeeze(-1)
        return logits, value

    def act(self, state: torch.Tensor) -> Tuple[int, torch.Tensor, torch.Tensor]:
        """Verilen state için aksiyon, log_prob ve değer döndürür."""
        logits, value = self.forward(state)
        probs = torch.softmax(logits, dim=-1)
        dist  = torch.distributions.Categorical(probs)
        action = dist.sample()
        log_prob = dist.log_prob(action)
        return action.item(), log_prob, value

def compute_gae(rewards: List[float], values: List[float], dones: List[bool], gamma: float, lam: float) -> Tuple[np.ndarray, np.ndarray]:
    """Genelleştirilmiş avantaj tahmini (GAE) ile getiriler ve avantajlar hesaplar."""
    n = len(rewards)
    returns    = np.zeros(n, dtype=np.float32)
    advantages = np.zeros(n, dtype=np.float32)
    next_value = 0.0
    adv        = 0.0
    for t in reversed(range(n)):
        mask  = 0.0 if dones[t] else 1.0
        delta = rewards[t] + gamma * next_value * mask - values[t]
        adv   = delta + gamma * lam * adv * mask
        advantages[t] = adv
        next_value    = values[t]
        returns[t]    = rewards[t] + gamma * (returns[t + 1] if t + 1 < n else 0.0) * mask
    return returns, advantages

def train_ppo(
    num_episodes: int = 2000,
    gamma: float       = 0.99,
    lam: float         = 0.95,
    clip_eps: float    = 0.2,
    lr: float          = 3e-4,
    epochs: int        = 4,
    batch_size: int    = 64,
    entropy_coeff: float = 0.01,
    value_coeff: float = 0.5,
    episode_days: int  = 14,
    log_every: int     = 50,
    save_path: str     = "ppo_policy.pt",
) -> None:
    """PPO algoritması ile aktör/eleştirmen ağını eğitir."""
    env = RotaMetanRLEnv(episode_days=episode_days)
    state_dim  = env.state_dim
    action_dim = env.action_size
    model      = ActorCritic(state_dim, action_dim)
    optimizer  = optim.Adam(model.parameters(), lr=lr)

    for episode in range(1, num_episodes + 1):
        states: List[np.ndarray]      = []
        actions: List[int]            = []
        old_log_probs: List[torch.Tensor] = []
        rewards: List[float]          = []
        values: List[float]           = []
        dones: List[bool]             = []

        toplam_odul = 0.0
        toplam_ton  = 0.0
        toplam_km   = 0.0

        state = env.reset()
        done  = False
        while not done:
            s_tensor = torch.from_numpy(state).float()
            action, log_prob, value = model.act(s_tensor)
            next_state, reward, done, info = env.step(action)
            # Trajektori kaydet
            states.append(state)
            actions.append(action)
            old_log_probs.append(log_prob.detach())
            rewards.append(reward)
            values.append(value.item())
            dones.append(done)
            # Metrikler
            toplam_odul += reward
            toplam_ton  += info.get("alinan_ton", 0.0)
            toplam_km   += info.get("km", 0.0) + info.get("km_back", 0.0)
            state = next_state

        # GAE ve returns hesapla
        returns, advantages = compute_gae(rewards, values, dones, gamma, lam)
        advantages = (advantages - advantages.mean()) / (advantages.std() + 1e-8)

        # Tenzörlere çevir
        states_tensor     = torch.tensor(states, dtype=torch.float32)
        actions_tensor    = torch.tensor(actions, dtype=torch.long)
        old_log_probs_tensor = torch.stack(old_log_probs)
        returns_tensor    = torch.tensor(returns, dtype=torch.float32)
        advantages_tensor = torch.tensor(advantages, dtype=torch.float32)

        # Mini‑batch güncelleme
        dataset_size = len(rewards)
        indices = np.arange(dataset_size)
        for _ in range(epochs):
            np.random.shuffle(indices)
            for start in range(0, dataset_size, batch_size):
                end = start + batch_size
                batch_idx = indices[start:end]
                b_states   = states_tensor[batch_idx]
                b_actions  = actions_tensor[batch_idx]
                b_old_log_probs = old_log_probs_tensor[batch_idx]
                b_returns  = returns_tensor[batch_idx]
                b_advantages = advantages_tensor[batch_idx]

                logits, values_pred = model(b_states)
                probs = torch.softmax(logits, dim=-1)
                dist  = torch.distributions.Categorical(probs)
                new_log_probs = dist.log_prob(b_actions)
                entropy       = dist.entropy().mean()

                ratio = (new_log_probs - b_old_log_probs).exp()
                surr1 = ratio * b_advantages
                surr2 = torch.clamp(ratio, 1.0 - clip_eps, 1.0 + clip_eps) * b_advantages
                policy_loss = -torch.min(surr1, surr2).mean()
                value_loss  = value_coeff * (b_returns - values_pred).pow(2).mean()
                entropy_loss= -entropy_coeff * entropy
                loss = policy_loss + value_loss + entropy_loss

                optimizer.zero_grad()
                loss.backward()
                optimizer.step()

        ton_km = (toplam_ton / toplam_km) if toplam_km > 0 else 0.0
        if episode % log_every == 0 or episode == 1:
            print(f"[Ep {episode:4d}] Ödül={toplam_odul:10.2f} TL | Ton={toplam_ton:6.2f} | "
                  f"KM={toplam_km:7.2f} | Ton/KM={ton_km:5.3f}")

    torch.save(model.state_dict(), save_path)
    print(f"\n[OK] PPO modeli '{save_path}' olarak kaydedildi.")

if __name__ == "__main__":
    train_ppo(
        num_episodes=1000,
        gamma=0.99,
        lam=0.95,
        clip_eps=0.2,
        lr=3e-4,
        epochs=4,
        batch_size=64,
        entropy_coeff=0.01,
        value_coeff=0.5,
        episode_days=14,
        log_every=50,
        save_path="ppo_policy.pt",
    )
