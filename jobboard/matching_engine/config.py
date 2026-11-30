"""Matching configuration.

Every number the placement team may want to tune lives here. In the real
application these values are stored in the `matching_config` database table
and edited from the admin dashboard; this dataclass supplies the defaults.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class Weights:
    """How much each factor contributes to the final 0-100 score (sums to 1)."""
    role: float = 0.20
    skills: float = 0.45
    experience: float = 0.20
    location: float = 0.10
    work_mode: float = 0.05

    def normalised(self) -> "Weights":
        total = self.role + self.skills + self.experience + self.location + self.work_mode
        if total <= 0:
            raise ValueError("Weights must add up to more than zero")
        return Weights(*(v / total for v in (self.role, self.skills, self.experience,
                                              self.location, self.work_mode)))


@dataclass
class FresherWeights:
    """Freshers have no work experience, so education eligibility replaces it."""
    role: float = 0.25
    skills: float = 0.50
    education: float = 0.10
    location: float = 0.10
    work_mode: float = 0.05


@dataclass
class Bands:
    """Score thresholds (percent). A score below `potential` is a Low match."""
    excellent: float = 85
    good: float = 70
    potential: float = 55


@dataclass
class MatchConfig:
    weights: Weights = field(default_factory=Weights)
    fresher_weights: FresherWeights = field(default_factory=FresherWeights)
    bands: Bands = field(default_factory=Bands)

    # --- skills ---
    mandatory_skill_weight: float = 1.0      # each mandatory skill counts this much
    preferred_skill_weight: float = 0.5      # preferred skills are a bonus, not a must
    min_mandatory_coverage: float = 0.40     # below this share of mandatory skills -> not recommended

    # --- experience ---
    experience_tolerance_years: float = 1.5  # gap that is still "acceptable"
    score_at_tolerance: float = 0.85         # experience score when gap == tolerance
    experience_zero_gap_years: float = 3.5   # gap at which experience score reaches 0
    max_experience_gap_years: float = 3.0    # beyond this gap the job is not recommended
    beyond_tolerance_max_score: float = 69   # gap > tolerance -> at most a Potential match
    overqualified_years: float = 4.0         # years above job max before a small penalty
    overqualified_score: float = 0.8

    # --- role ---
    adjacent_role_score: float = 0.6         # e.g. Java backend candidate vs Full-stack Java job

    # --- location / work mode ---
    location_mismatch_score: float = 0.3
    work_mode_partial_score: float = 0.6     # hybrid vs on-site preference
    work_mode_mismatch_score: float = 0.3

    # --- freshers ---
    fresher_batch_window: int = 2            # current year + this many previous graduation years

    # --- output ---
    min_score_to_store: float = 40           # matches below this are not saved at all

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "MatchConfig":
        """Build a config from a (partial) dict, e.g. a JSON row from the database."""
        data = dict(data or {})
        cfg = cls()
        if "weights" in data:
            cfg.weights = Weights(**{**asdict(cfg.weights), **data.pop("weights")})
        if "fresher_weights" in data:
            cfg.fresher_weights = FresherWeights(**{**asdict(cfg.fresher_weights),
                                                    **data.pop("fresher_weights")})
        if "bands" in data:
            cfg.bands = Bands(**{**asdict(cfg.bands), **data.pop("bands")})
        for key, value in data.items():
            if not hasattr(cfg, key):
                raise KeyError(f"Unknown matching setting: {key}")
            setattr(cfg, key, value)
        cfg.validate()
        return cfg

    def validate(self) -> None:
        b = self.bands
        if not (100 >= b.excellent > b.good > b.potential >= 0):
            raise ValueError("Bands must satisfy 100 >= excellent > good > potential >= 0")
        if self.experience_zero_gap_years <= self.experience_tolerance_years:
            raise ValueError("experience_zero_gap_years must be larger than the tolerance")
        self.weights.normalised()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
