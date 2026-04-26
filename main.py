from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from utils.database import Base, engine, run_migrations

# Import models so SQLAlchemy registers them before create_all
import models.user  # noqa: F401
import models.scraper  # noqa: F401

from routes.auth import router as auth_router
from routes.sites import router as sites_router
from routes.scraper import router as scraper_router
from routes.celebrities import router as celebrities_router
from routes.benchmark import router as benchmark_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    run_migrations(engine)
    # Mark any runs still "running" from a previous server process as failed
    from datetime import datetime
    from utils.database import SessionLocal
    from models.scraper import ScrapingRun
    _db = SessionLocal()
    try:
        orphans = _db.query(ScrapingRun).filter(ScrapingRun.status == "running").all()
        for run in orphans:
            run.status = "failed"
            run.error_message = "Server restarted while run was in progress"
            run.finished_at = datetime.utcnow()
        if orphans:
            _db.commit()
    finally:
        _db.close()
    yield


app = FastAPI(title="CelebTracker", version="1.0.0", lifespan=lifespan)

app.include_router(auth_router)
app.include_router(sites_router)
app.include_router(scraper_router)
app.include_router(celebrities_router)
app.include_router(benchmark_router)

# Serve React dashboard if built
_frontend_dist = Path(__file__).parent / "frontend" / "dist"
if _frontend_dist.exists():
    app.mount("/", StaticFiles(directory=str(_frontend_dist), html=True), name="frontend")
else:
    @app.get("/")
    def read_root():
        return {"message": "CelebTracker API — see /docs"}
