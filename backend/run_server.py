"""Launch script for DubPlayer AI FastAPI backend."""

import uvicorn
from app.config import settings


if __name__ == "__main__":
    print(f"Starting DubPlayer AI backend on http://{settings.host}:{settings.port}")
    print(f"Web test player: http://localhost:{settings.port}/")
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
        ws_max_size=16 * 1024 * 1024,
    )
