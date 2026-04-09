"""
Game API routes for the Path Optimisation (TSP) game.

Manages game lifecycle: creation, state retrieval, and path validation.
"""

from __future__ import annotations

import math
import time

from fastapi import APIRouter, HTTPException

from models import (
    Difficulty,
    GameMode,
    GameState,
    GameStateResponse,
    GameStatus,
    NewGameRequest,
    ScoreBreakdown,
    ValidatePathRequest,
    ValidationResponse,
)
from graph_generator import generate_graph
from tsp_solver import (
    compute_path_cost,
    solve_tsp_cycle,
    solve_tsp_path,
)

router = APIRouter(prefix="/api/game", tags=["game"])

# ── In-memory game store ──────────────────────────────────────────────
_games: dict[str, GameState] = {}


def _edge_dicts(game: GameState) -> list[dict]:
    """Convert Edge models to dicts for the solver."""
    return [e.model_dump() for e in game.edges]


# ── POST /api/game/new ───────────────────────────────────────────────

@router.post("/new", response_model=GameStateResponse)
def new_game(req: NewGameRequest):
    nodes, edges, origin, destination, time_limit, grid_size = generate_graph(
        req.difficulty, req.mode
    )

    # Build game state
    game = GameState(
        difficulty=req.difficulty,
        mode=req.mode,
        nodes=nodes,
        edges=edges,
        origin=origin,
        destination=destination,
        time_limit=time_limit,
        grid_size=grid_size,
        optimal_cost=0.0,      # Placeholder – computed below
        created_at=time.time(),
    )

    # Compute optimal solution
    node_ids = [n.id for n in nodes]
    edge_dicts = _edge_dicts(game)

    if req.mode == GameMode.CLOSED:
        game.optimal_cost = solve_tsp_cycle(node_ids, edge_dicts, origin)
    else:
        game.optimal_cost = solve_tsp_path(node_ids, edge_dicts, origin, destination)

    # Guard against unsolvable puzzles (should not happen with MST protection)
    if math.isinf(game.optimal_cost):
        # Retry once with a fresh graph
        return new_game(req)

    _games[game.game_id] = game

    return GameStateResponse(
        game_id=game.game_id,
        difficulty=game.difficulty,
        mode=game.mode,
        status=game.status,
        nodes=game.nodes,
        edges=[e for e in game.edges if not e.blocked],   # Hide blocked edges from client
        origin=game.origin,
        destination=game.destination,
        time_limit=game.time_limit,
        grid_size=game.grid_size,
    )


# ── GET /api/game/{game_id} ──────────────────────────────────────────

@router.get("/{game_id}", response_model=GameStateResponse)
def get_game(game_id: str):
    game = _games.get(game_id)
    if not game:
        raise HTTPException(404, "Game not found")

    return GameStateResponse(
        game_id=game.game_id,
        difficulty=game.difficulty,
        mode=game.mode,
        status=game.status,
        nodes=game.nodes,
        edges=[e for e in game.edges if not e.blocked],
        origin=game.origin,
        destination=game.destination,
        time_limit=game.time_limit,
        grid_size=game.grid_size,
    )


# ── POST /api/game/{game_id}/validate ────────────────────────────────

@router.post("/{game_id}/validate", response_model=ValidationResponse)
def validate_path(game_id: str, req: ValidatePathRequest):
    game = _games.get(game_id)
    if not game:
        raise HTTPException(404, "Game not found")

    path = req.path
    node_ids = {n.id for n in game.nodes}
    edge_dicts = _edge_dicts(game)

    # ── Structural checks ─────────────────────────────────────────
    # 1. Path must start at origin
    if not path or path[0] != game.origin:
        return ValidationResponse(
            valid=False,
            all_visited=False,
            path_cost=0,
            score=ScoreBreakdown(),
            message="Path must start at the origin node.",
        )

    # 2. Closed-loop: path must end at origin
    if game.mode == GameMode.CLOSED and path[-1] != game.origin:
        return ValidationResponse(
            valid=False,
            all_visited=False,
            path_cost=0,
            score=ScoreBreakdown(),
            message="Closed-loop path must return to the origin.",
        )

    # 3. Open-path: path must end at destination
    if game.mode == GameMode.OPEN and path[-1] != game.destination:
        return ValidationResponse(
            valid=False,
            all_visited=False,
            path_cost=0,
            score=ScoreBreakdown(),
            message="Open path must end at the destination node.",
        )

    # 4. Compute cost (validates edges exist)
    path_cost = compute_path_cost(path, edge_dicts)
    if path_cost is None:
        return ValidationResponse(
            valid=False,
            all_visited=False,
            path_cost=0,
            score=ScoreBreakdown(),
            message="Invalid path: some edges do not exist or are blocked.",
        )

    # 5. Check all nodes visited (ignore origin duplicate in closed loop)
    visited = set(path)
    all_visited = node_ids.issubset(visited)

    if not all_visited:
        missing = node_ids - visited
        labels = [n.label for n in game.nodes if n.id in missing]
        return ValidationResponse(
            valid=True,
            all_visited=False,
            path_cost=path_cost,
            score=ScoreBreakdown(),
            message=f"Missing checkpoints: {', '.join(labels)}",
        )

    # 6. Check for duplicate visits (except origin in closed loop)
    interior = path[1:-1] if game.mode == GameMode.CLOSED else path[1:]
    if len(interior) != len(set(interior)):
        return ValidationResponse(
            valid=False,
            all_visited=True,
            path_cost=path_cost,
            score=ScoreBreakdown(),
            message="Path visits some nodes more than once.",
        )

    # ── Scoring ───────────────────────────────────────────────────
    elapsed = time.time() - game.created_at
    time_remaining = max(0.0, game.time_limit - elapsed)

    base = 1000
    efficiency = int(1000 * (game.optimal_cost / path_cost)) if path_cost > 0 else 1000
    efficiency = min(efficiency, 1000)
    time_bonus = max(0, int(500 * (time_remaining / game.time_limit)))

    is_optimal = abs(path_cost - game.optimal_cost) < 0.01
    total = base + efficiency + time_bonus

    score = ScoreBreakdown(
        base=base,
        efficiency_bonus=efficiency,
        time_bonus=time_bonus,
        total=total,
        is_optimal=is_optimal,
    )

    # Mark game as won
    game.status = GameStatus.WON

    label = "🏆 Perfect route!" if is_optimal else "✅ All checkpoints visited!"
    return ValidationResponse(
        valid=True,
        all_visited=True,
        path_cost=path_cost,
        score=score,
        message=label,
    )
