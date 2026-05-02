from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config.settings import settings
from app.routes.chat import router as chat_router
from app.routes.files import router as files_router

app = FastAPI(
    title=settings.APP_NAME,
    description="Chat with services: web search, document analysis, CSV analysis, browser automation, vector search.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat_router)
app.include_router(files_router)


@app.get("/health")
async def health_check():
    return {"status": "healthy", "model": settings.CHAT_MODEL}


_generated_dir = Path(settings.UPLOAD_FOLDER_PATH) / "generated"
_generated_dir.mkdir(parents=True, exist_ok=True)
app.mount(
    "/generated",
    StaticFiles(directory=str(_generated_dir)),
    name="generated",
)

_static_dir = Path(__file__).parent / "static"
if _static_dir.exists():
    app.mount("/", StaticFiles(directory=str(_static_dir), html=True), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG,
    )
