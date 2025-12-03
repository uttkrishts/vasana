#!/usr/bin/env python3
"""
Convenience script to run the Health Summary System.
"""

import os
import sys

# Add backend to path
sys.path.insert(0, os.path.dirname(__file__))

from backend.main import app, settings

if __name__ == "__main__":
    import uvicorn

    print(
        f"""
╔═══════════════════════════════════════════════════╗
║   🏥 Health Summary System Starting...            ║
╚═══════════════════════════════════════════════════╝

Server:   http://{settings.server.host}:{settings.server.port}
API Docs: http://{settings.server.host}:{settings.server.port}/docs
Debug:    {settings.server.debug}

Press CTRL+C to stop the server
"""
    )

    uvicorn.run(
        "backend.main:app",
        host=settings.server.host,
        port=settings.server.port,
        reload=settings.server.debug,
        log_level="info",
    )
