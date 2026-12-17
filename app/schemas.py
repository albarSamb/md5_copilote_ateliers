"""API input and output models."""

from typing import Literal

from pydantic import BaseModel, computed_field


class HealthStatus(BaseModel):
    postgres: bool
    neo4j: bool

    @computed_field
    @property
    def status(self) -> Literal["ok", "degraded"]:
        return "ok" if self.postgres and self.neo4j else "degraded"


class KeepaliveResult(BaseModel):
    heartbeat_at: str
