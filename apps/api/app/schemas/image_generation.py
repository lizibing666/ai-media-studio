"""Image generation status. Keys and base URLs never leave the server."""

from pydantic import BaseModel


class ImageStatusResponse(BaseModel):
    configured: bool
    provider: str
    model: str
