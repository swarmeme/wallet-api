import os
from pathlib import Path

from .server import run


if __name__ == "__main__":
    database_path = os.environ.get("WALLET_DB", "wallet.db")
    Path(database_path).parent.mkdir(parents=True, exist_ok=True)
    port = int(os.environ.get("PORT", "8000"))
    run(database_path, port)

