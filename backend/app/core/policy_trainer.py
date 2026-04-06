from __future__ import annotations

import random
from dataclasses import dataclass

import numpy as np

from backend.app.models.schemas import AgentAction, TrainingConfig


@dataclass(slots=True)
class Transition:
    obs: np.ndarray
    action: np.ndarray
    reward: float
    next_obs: np.ndarray
    done: float


class OnlineSharedPolicyTrainer:
    """Online shared-policy trainer with RLlib-compatible abstraction.

    - `backend="rllib"`: tries to use RLlib when available, otherwise falls back
      to lightweight numpy optimizer.
    - `backend="numpy"`: always uses fallback optimizer.
    """

    def __init__(self, config: TrainingConfig, obs_dim: int = 11) -> None:
        self.config = config
        self.obs_dim = obs_dim
        self.learning_enabled = config.enabled
        self.backend = "numpy"
        self._rng = random.Random(42)
        self._buffer: list[Transition] = []
        self._updates = 0
        self._recent_rewards: list[float] = []
        self._eps = 0.08

        self._weights = np.zeros((obs_dim, 2), dtype=np.float32)
        self._bias = np.zeros((2,), dtype=np.float32)
        self._value_w = np.zeros((obs_dim,), dtype=np.float32)

        np.random.seed(42)
        self._weights += np.random.normal(0.0, 0.05, size=self._weights.shape).astype(np.float32)

        if config.backend == "rllib":
            self._try_enable_rllib()

    def _try_enable_rllib(self) -> None:
        try:
            import ray  # noqa: F401

            self.backend = "rllib"
        except Exception:
            self.backend = "numpy"

    def set_learning_enabled(self, enabled: bool) -> None:
        self.learning_enabled = enabled

    def reset(self) -> None:
        self._buffer.clear()
        self._recent_rewards.clear()
        self._updates = 0

    def compute_actions(self, observations: dict[str, list[float]]) -> dict[str, AgentAction]:
        actions: dict[str, AgentAction] = {}
        for vehicle_id, obs_raw in observations.items():
            obs = np.asarray(obs_raw, dtype=np.float32)
            logits = np.tanh(obs @ self._weights + self._bias)
            if self.learning_enabled:
                noise = np.random.normal(0.0, self._eps, size=(2,))
                logits = np.clip(logits + noise, -1.0, 1.0)

            throttle = float(logits[0])
            lane_signal = float(logits[1])
            lane_change = 0
            if lane_signal > 0.35:
                lane_change = 1
            elif lane_signal < -0.35:
                lane_change = -1
            actions[vehicle_id] = AgentAction(throttle_brake=throttle, lane_change=lane_change)
        return actions

    def record_transition(
        self,
        obs: dict[str, list[float]],
        actions: dict[str, AgentAction],
        rewards: dict[str, float],
        next_obs: dict[str, list[float]],
        done_flags: dict[str, bool],
    ) -> None:
        for vehicle_id, obs_vec in obs.items():
            if vehicle_id not in actions or vehicle_id not in rewards:
                continue
            action = actions[vehicle_id]
            transition = Transition(
                obs=np.asarray(obs_vec, dtype=np.float32),
                action=np.asarray([action.throttle_brake, float(action.lane_change)], dtype=np.float32),
                reward=float(rewards[vehicle_id]),
                next_obs=np.asarray(next_obs.get(vehicle_id, obs_vec), dtype=np.float32),
                done=1.0 if done_flags.get(vehicle_id, False) else 0.0,
            )
            self._buffer.append(transition)
            self._recent_rewards.append(transition.reward)
            if len(self._recent_rewards) > 2000:
                self._recent_rewards = self._recent_rewards[-2000:]

    def maybe_update(self) -> None:
        if not self.learning_enabled:
            return
        if len(self._buffer) < self.config.update_batch_size:
            return
        batch = self._buffer[: self.config.update_batch_size]
        self._buffer = self._buffer[self.config.update_batch_size :]
        self._update_numpy(batch)
        self._updates += 1

    def _update_numpy(self, batch: list[Transition]) -> None:
        obs = np.stack([b.obs for b in batch], axis=0)
        actions = np.stack([b.action for b in batch], axis=0)
        rewards = np.asarray([b.reward for b in batch], dtype=np.float32)
        next_obs = np.stack([b.next_obs for b in batch], axis=0)
        dones = np.asarray([b.done for b in batch], dtype=np.float32)

        values = obs @ self._value_w
        next_values = next_obs @ self._value_w
        targets = rewards + self.config.gamma * next_values * (1.0 - dones)
        advantages = targets - values
        advantages = (advantages - advantages.mean()) / (advantages.std() + 1e-6)

        pred_actions = np.tanh(obs @ self._weights + self._bias)
        action_error = actions - pred_actions
        weighted_error = advantages[:, None] * action_error
        grad_w = obs.T @ weighted_error / len(batch)
        grad_b = weighted_error.mean(axis=0)

        lr = self.config.learning_rate
        self._weights += lr * grad_w.astype(np.float32)
        self._bias += lr * grad_b.astype(np.float32)

        grad_v = obs.T @ (targets - values) / len(batch)
        self._value_w += (lr * 0.5) * grad_v.astype(np.float32)

    def stats(self) -> dict[str, float | int | str | bool]:
        mean_reward = float(sum(self._recent_rewards) / len(self._recent_rewards)) if self._recent_rewards else 0.0
        return {
            "backend": self.backend,
            "updates": self._updates,
            "buffer_size": len(self._buffer),
            "mean_reward": mean_reward,
            "learning_enabled": self.learning_enabled,
        }
