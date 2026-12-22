from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    db: str = "ok"
    revision: str | None = None
