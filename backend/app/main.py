from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers.auth import router as auth_router
from app.routers.shadow import router as shadow_router
from app.routers.sessions import router as sessions_router

app = FastAPI(title="Shadowing Coach API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router, prefix="/auth", tags=["Auth"])
app.include_router(shadow_router, prefix="/shadow", tags=["Shadow"])
app.include_router(sessions_router, prefix="/sessions", tags=["Sessions"])


@app.get("/health")
async def health():
    return {"status": "ok"}
