"""FastAPI application entry point for the Path Optimisation (TSP) game."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from game import router as game_router

app = FastAPI(
    title="Path Optimisation (TSP) Game",
    version="1.0.0",
    description="Find the shortest path visiting all checkpoints!",
)

# ── CORS (allow frontend) ────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routes ────────────────────────────────────────────────────────────
app.include_router(game_router)


@app.get("/api/health")
def health():
    return {"status": "ok", "game": "Path Optimisation (TSP)"}
