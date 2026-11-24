"""Standalone recommendation publisher."""

import asyncio

from app.worker.runtime import run_service

if __name__ == "__main__":
    asyncio.run(run_service("publisher"))
