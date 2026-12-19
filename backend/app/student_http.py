"""Production-style account entry point; no shared development-token identity."""
import os
from contextlib import asynccontextmanager

from ai.provider import load_dotenv

load_dotenv()
os.environ["PATHPILOT_IDENTITY_MODE"] = "accounts"

from .business_http import app, initialize_dev
from .student_auth import database_path


@asynccontextmanager
async def lifespan(_app):
    os.environ["PATHPILOT_DEV_DB"] = str(database_path())
    initialize_dev(database_path(), phase2=True)
    yield


app.router.lifespan_context = lifespan
