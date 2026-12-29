from __future__ import annotations

import os

import uvicorn


def main() -> None:
    host = os.environ.get("APP_HOST", "127.0.0.1")
    port = int(os.environ.get("APP_PORT", "8000"))
    reload_enabled = os.environ.get("APP_RELOAD", "").strip().lower() in {"1", "true", "yes"}
    uvicorn.run("backend.app:app", host=host, port=port, reload=reload_enabled)


if __name__ == "__main__":
    main()
