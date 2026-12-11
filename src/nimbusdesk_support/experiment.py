import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field


class ExperimentConfig(BaseModel):
    name: str
    prompt_version: str
    knowledge_ranking: Literal["vector", "hybrid"]
    knowledge_limit: int = Field(ge=1, le=10)
    memory_limit: int = Field(ge=0, le=10)
    agent_max_steps: int = Field(ge=1, le=4)
    max_tool_calls: int = Field(ge=1, le=10)
    max_llm_calls: int = Field(default=4, ge=2, le=5)


@lru_cache(maxsize=2)
def get_experiment_config() -> ExperimentConfig:
    name = os.environ.get("CONFIG", "baseline")
    if name not in {"baseline", "candidate"}:
        raise ValueError(f"Unknown experiment config: {name}")

    path = Path("configs") / f"{name}.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    return ExperimentConfig.model_validate(payload)
