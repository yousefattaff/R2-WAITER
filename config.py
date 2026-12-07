"""Minimal settings: UI paths, tables, TurtleBot/rosbridge, and window behavior."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).parent.resolve()
CONFIG_JSON = ROOT / "config.json"


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ROBOT_APP_")
    name: str = "Waiter Robot"
    version: str = "2.1.0"
    language: str = "ar"
    full_screen: bool = True


class PathSettings(BaseSettings):
    ui_file: Path = ROOT / "orders.ui"
    locations_file: Path = ROOT / "locations.json"


class TableSettings(BaseSettings):
    total_count: int = 12


class TurtleLinkSettings(BaseSettings):
    """Face page <-> TurtleBot via rosbridge and desktop Nav2 bridge."""

    model_config = SettingsConfigDict(extra="ignore")
    rosbridge_url: str = "ws://localhost:9090"
    cmd_vel_topic: str = "/cmd_vel"
    cmd_vel_message_type: str = "geometry_msgs/msg/Twist"
    nav_action: str = "/navigate_to_pose"
    optimize_route: bool = True


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ROBOT_",
        env_nested_delimiter="__",
        extra="ignore",
    )

    app: AppSettings = Field(default_factory=AppSettings)
    paths: PathSettings = Field(default_factory=PathSettings)
    tables: TableSettings = Field(default_factory=TableSettings)
    turtle: TurtleLinkSettings = Field(default_factory=TurtleLinkSettings)

    @classmethod
    def from_json(cls, json_path: Path = CONFIG_JSON) -> Settings:
        if json_path.exists():
            raw = json.loads(json_path.read_text(encoding="utf-8"))
            return cls(**raw)
        return cls()

    def save(self, json_path: Path = CONFIG_JSON) -> None:
        tmp = json_path.with_suffix(".tmp")
        tmp.write_text(self.model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(json_path)


settings: Settings = Settings.from_json()
