"""Flexible candidate-job matching engine for the AI Job Vacancy Automation Platform."""
from .config import MatchConfig, Weights, FresherWeights, Bands
from .experience import parse_experience, experience_score
from .matcher import Candidate, Job, MatchResult, match, eligible_batches, FRESHER, EXPERIENCED
from .roles import classify_role, infer_family, is_non_it
from .skills import normalise_skill, normalise_skills

__all__ = ["MatchConfig", "Weights", "FresherWeights", "Bands", "parse_experience",
           "experience_score", "Candidate", "Job", "MatchResult", "match", "eligible_batches",
           "FRESHER", "EXPERIENCED", "classify_role", "infer_family", "is_non_it", "normalise_skill",
           "normalise_skills"]
