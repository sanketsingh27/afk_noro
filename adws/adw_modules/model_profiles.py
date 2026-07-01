"""ADW model profile mapping for OMP-backed execution."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Optional

import yaml
from pydantic import BaseModel, Field


class ModelProfile(BaseModel):
    model: str


class ModelProfiles(BaseModel):
    default_profile: str = "base"
    profiles: Dict[str, ModelProfile] = Field(default_factory=dict)
    commands: Dict[str, str] = Field(default_factory=dict)


def default_model_profiles_path() -> str:
    project_root = Path(__file__).resolve().parents[2]
    return str(project_root / "adws" / "adw_model_profiles.yml")


def normalize_command(command: str) -> str:
    return command.removeprefix("/")


def load_model_profiles(path: Optional[str] = None) -> ModelProfiles:
    config_path = path or os.getenv("ADW_MODEL_PROFILES_PATH") or default_model_profiles_path()
    with open(config_path, "r") as f:
        data = yaml.safe_load(f) or {}
    return ModelProfiles(**data)


def resolve_model_for_command(
    command: str,
    model_set: str = "base",
    profiles: Optional[ModelProfiles] = None,
) -> str:
    explicit = os.getenv("ADW_OMP_MODEL")
    if explicit:
        return explicit

    config = profiles or load_model_profiles()
    normalized = normalize_command(command)
    profile_name = config.commands.get(normalized)

    if model_set == "heavy" and "heavy" in config.profiles:
        profile_name = "heavy" if profile_name in {None, "base"} else profile_name

    if not profile_name:
        profile_name = model_set if model_set in config.profiles else config.default_profile

    profile = config.profiles.get(profile_name)
    if not profile:
        fallback = config.profiles.get(config.default_profile)
        if not fallback:
            raise ValueError(
                f"No model profile found for command={command!r}, model_set={model_set!r}, "
                f"default_profile={config.default_profile!r}"
            )
        return fallback.model

    return profile.model
