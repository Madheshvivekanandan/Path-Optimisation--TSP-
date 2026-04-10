"""Pydantic models for the Path Optimisation (TSP) game."""

from __future__ import annotations

import uuid
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


# ── Enums ──────────────────────────────────────────────────────────────

class Difficulty(str, Enum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class GameMode(str, Enum):
    CLOSED = "closed"   # Return to origin
    OPEN = "open"       # Reach a destination


class GameStatus(str, Enum):
    ACTIVE = "active"
    WON = "won"
    LOST = "lost"


# ── Grid cell types ───────────────────────────────────────────────────

class CellType(str, Enum):
    EMPTY = "empty"           # Passable grid cell (grey dot)
    BLOCKED = "blocked"       # Obstacle (dark square)
    CHECKPOINT = "checkpoint" # Must-visit node (coloured dot)
    ORIGIN = "origin"         # Start node
    DESTINATION = "destination"  # End node (open-path mode)


# ── Graph primitives ──────────────────────────────────────────────────

class GridCell(BaseModel):
    """Represents one cell in the grid."""
    row: int
    col: int
    cell_type: CellType = CellType.EMPTY
    label: str = ""             # Label for checkpoint nodes (A, B, C …)
    node_id: Optional[int] = None  # Only set for checkpoint/origin/destination cells


class Node(BaseModel):
    id: int
    x: int                          # Grid column (0-based)
    y: int                          # Grid row    (0-based)
    label: str                      # Display label (A, B, C …)
    is_origin: bool = False
    is_destination: bool = False


class Edge(BaseModel):
    source: int                     # Node id
    target: int                     # Node id
    weight: float                   # Cost / distance
    blocked: bool = False           # True = cannot traverse


# ── Requests ──────────────────────────────────────────────────────────

class NewGameRequest(BaseModel):
    difficulty: Difficulty = Difficulty.EASY
    mode: GameMode = GameMode.CLOSED


class ValidatePathRequest(BaseModel):
    path: list[int]                 # Ordered list of node ids


# ── Responses ─────────────────────────────────────────────────────────

class ScoreBreakdown(BaseModel):
    base: int = 1000
    efficiency_bonus: int = 0
    time_bonus: int = 0
    total: int = 0
    is_optimal: bool = False


class ValidationResponse(BaseModel):
    valid: bool                     # Is the path structurally valid?
    all_visited: bool               # Did the path visit every checkpoint?
    path_cost: float
    optimal_cost: float = 0.0      # Best possible cost; 0 when not applicable
    optimal_path: list[int] = []   # Full grid-cell path for non-optimal wins
    score: ScoreBreakdown
    message: str


class GameStateResponse(BaseModel):
    game_id: str
    difficulty: Difficulty
    mode: GameMode
    status: GameStatus
    nodes: list[Node]
    edges: list[Edge]
    origin: int                     # Node id
    destination: Optional[int]      # Node id (only for open-path mode)
    time_limit: int                 # Seconds
    grid_size: int                  # e.g. 6, 8, 10
    grid: list[list[str]]          # 2D array of cell types for rendering
    checkpoints: list[dict]        # List of {node_id, row, col, label} for checkpoint cells


# ── Internal game state (not exposed directly) ───────────────────────

class GameState(BaseModel):
    game_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    difficulty: Difficulty
    mode: GameMode
    status: GameStatus = GameStatus.ACTIVE
    nodes: list[Node]
    edges: list[Edge]
    origin: int
    destination: Optional[int] = None
    time_limit: int
    grid_size: int
    optimal_cost: float             # Pre-calculated; never sent to client
    created_at: float               # time.time()
    grid: list[list[str]] = []     # 2D grid of cell types
    checkpoints: list[dict] = []   # Checkpoint info for frontend
    optimal_path: list[int] = []   # Full grid-cell node sequence for replay
