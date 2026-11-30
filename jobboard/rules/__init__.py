"""Text rules (skills, role families, experience), shared with the matching engine."""
from ..matching_engine.experience import parse_experience
from ..matching_engine.roles import classify_role, infer_family, is_non_it
from ..matching_engine.skills import SYNONYMS, normalise_skill, normalise_skills
