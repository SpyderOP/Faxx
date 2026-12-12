"""Safe launcher for FAXX ensuring the working directory is inside the project."""

import os
from pathlib import Path
import uvicorn

from app.config import APP_HOST, APP_PORT

if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parent)
    uvicorn.run("app.main:app", host=APP_HOST, port=APP_PORT, reload=True)
