"""
Graph generator for the Path Optimisation game.

Generates a grid-based puzzle where:
- Every cell is either empty (passable), blocked (obstacle), or a checkpoint.
- Checkpoint nodes are the "cities" the player must visit.
- Edges connect only 4-directionally adjacent non-blocked cells.
- The grid is always connected (BFS verified).
- Puzzles are guaranteed solvable: there exists an ordering of checkpoints
  such that the player can walk between consecutive ones without crossing
  any other checkpoint (since visited checkpoints block the path).
"""

from __future__ import annotations

import math
import random
from collections import deque
from itertools import permutations
from typing import Optional

from models import Difficulty, GameMode, Node, Edge


# ── Difficulty presets ────────────────────────────────────────────────

DIFFICULTY_CONFIG = {
    Difficulty.EASY: {
        "checkpoint_count": (4, 5),
        "grid_size": 7,
        "obstacle_ratio": 0.15,     # ~15% of cells are obstacles
        "weighted": False,
        "time_limit": 60,
        "min_cp_spacing": 2,        # Minimum Manhattan distance between checkpoints
    },
    Difficulty.MEDIUM: {
        "checkpoint_count": (6, 8),
        "grid_size": 9,
        "obstacle_ratio": 0.22,
        "weighted": True,
        "time_limit": 90,
        "min_cp_spacing": 2,
    },
    Difficulty.HARD: {
        "checkpoint_count": (8, 11),
        "grid_size": 10,
        "obstacle_ratio": 0.28,
        "weighted": True,
        "time_limit": 120,
        "min_cp_spacing": 2,
    },
}

DIRS = [(0, 1), (0, -1), (1, 0), (-1, 0)]  # 4-directional adjacency


# ── Helpers ───────────────────────────────────────────────────────────

def _bfs_connected(grid: list[list[str]], start: tuple[int, int], grid_size: int) -> set[tuple[int, int]]:
    """BFS from start, returns set of all reachable empty cells."""
    visited: set[tuple[int, int]] = set()
    q: deque[tuple[int, int]] = deque()
    q.append(start)
    visited.add(start)
    while q:
        r, c = q.popleft()
        for dr, dc in DIRS:
            nr, nc = r + dr, c + dc
            if 0 <= nr < grid_size and 0 <= nc < grid_size and (nr, nc) not in visited:
                if grid[nr][nc] != "blocked":
                    visited.add((nr, nc))
                    q.append((nr, nc))
    return visited


def _ensure_connected(grid: list[list[str]], grid_size: int) -> bool:
    """Check that all non-blocked cells are connected."""
    start = None
    empty_count = 0
    for r in range(grid_size):
        for c in range(grid_size):
            if grid[r][c] != "blocked":
                empty_count += 1
                if start is None:
                    start = (r, c)
    if start is None:
        return False
    reachable = _bfs_connected(grid, start, grid_size)
    return len(reachable) == empty_count


def _bfs_shortest_path(grid: list[list[str]], start: tuple[int, int], end: tuple[int, int], grid_size: int) -> int:
    """BFS shortest path distance between two cells. Returns -1 if unreachable."""
    if start == end:
        return 0
    visited: set[tuple[int, int]] = {start}
    q: deque[tuple[tuple[int, int], int]] = deque()
    q.append((start, 0))
    while q:
        (r, c), dist = q.popleft()
        for dr, dc in DIRS:
            nr, nc = r + dr, c + dc
            if 0 <= nr < grid_size and 0 <= nc < grid_size and (nr, nc) not in visited:
                if grid[nr][nc] != "blocked":
                    if (nr, nc) == end:
                        return dist + 1
                    visited.add((nr, nc))
                    q.append(((nr, nc), dist + 1))
    return -1


def _bfs_avoiding_checkpoints(
    grid: list[list[str]],
    start: tuple[int, int],
    end: tuple[int, int],
    grid_size: int,
    forbidden: set[tuple[int, int]],
) -> bool:
    """BFS from start to end, treating `forbidden` cells as impassable.

    Used to check whether a player can walk from one checkpoint to
    another without stepping on any other checkpoint.
    """
    if start == end:
        return True
    visited: set[tuple[int, int]] = {start}
    q: deque[tuple[int, int]] = deque([start])
    while q:
        r, c = q.popleft()
        for dr, dc in DIRS:
            nr, nc = r + dr, c + dc
            if 0 <= nr < grid_size and 0 <= nc < grid_size and (nr, nc) not in visited:
                if grid[nr][nc] == "blocked":
                    continue
                if (nr, nc) in forbidden:
                    # We can step onto `end` even if it's a checkpoint
                    if (nr, nc) == end:
                        return True
                    continue
                if (nr, nc) == end:
                    return True
                visited.add((nr, nc))
                q.append((nr, nc))
    return False


def _build_checkpoint_reachability(
    grid: list[list[str]],
    all_cp_positions: list[tuple[int, int]],
    grid_size: int,
) -> list[list[bool]]:
    """Build a boolean adjacency matrix for checkpoints.

    reach[i][j] is True if the player can walk from checkpoint i to
    checkpoint j on the grid without stepping on any OTHER checkpoint.
    """
    n = len(all_cp_positions)
    reach = [[False] * n for _ in range(n)]
    cp_set = set(all_cp_positions)

    for i in range(n):
        for j in range(n):
            if i == j:
                reach[i][j] = True
                continue
            # Forbidden = all checkpoints except i (start) and j (destination)
            forbidden = cp_set - {all_cp_positions[i], all_cp_positions[j]}
            reach[i][j] = _bfs_avoiding_checkpoints(
                grid, all_cp_positions[i], all_cp_positions[j],
                grid_size, forbidden,
            )
    return reach


def _has_hamiltonian_path(
    reach: list[list[bool]],
    start: int,
    end: int | None,
) -> bool:
    """Check if a Hamiltonian path exists from `start` to `end` (or any end if end is None)
    in the checkpoint reachability graph using DP + bitmask (Held-Karp style).

    n ≤ 13 (11 checkpoints + origin + maybe destination), so 2^13 = 8192 states — fast.
    """
    n = len(reach)
    if n <= 1:
        return True

    ALL = (1 << n) - 1
    # dp[S][v] = True if we can visit exactly the set S of nodes, ending at v
    dp = [[False] * n for _ in range(1 << n)]
    dp[1 << start][start] = True

    for S in range(1 << n):
        for u in range(n):
            if not dp[S][u]:
                continue
            for v in range(n):
                if S & (1 << v):
                    continue
                if reach[u][v]:
                    dp[S | (1 << v)][v] = True

    if end is not None:
        return dp[ALL][end]
    else:
        # Closed-loop: must return to start
        for u in range(n):
            if dp[ALL][u] and reach[u][start]:
                return True
        return False


def _is_puzzle_solvable(
    grid: list[list[str]],
    grid_size: int,
    origin_pos: tuple[int, int],
    dest_pos: tuple[int, int] | None,
    checkpoint_positions: list[tuple[int, int]],
    mode: GameMode,
) -> bool:
    """Verify the puzzle is solvable under actual game rules.

    The player must visit all checkpoints. Visited checkpoints block
    the path (can't be stepped on again). This checks that there exists
    an ordering of checkpoints where each consecutive pair is reachable
    without crossing another checkpoint.
    """
    # Build the ordered list: origin first, then checkpoints, then destination
    all_cp = [origin_pos] + checkpoint_positions
    start_idx = 0
    end_idx = None
    if dest_pos:
        all_cp.append(dest_pos)
        end_idx = len(all_cp) - 1

    reach = _build_checkpoint_reachability(grid, all_cp, grid_size)

    if mode == GameMode.OPEN:
        return _has_hamiltonian_path(reach, start_idx, end_idx)
    else:
        return _has_hamiltonian_path(reach, start_idx, end=None)


# ── Main generator ────────────────────────────────────────────────────

def generate_graph(
    difficulty: Difficulty,
    mode: GameMode,
) -> tuple[list[Node], list[Edge], int, Optional[int], int, int, list[list[str]], list[dict]]:
    """Generate a grid-based puzzle.

    Returns
    -------
    nodes, edges, origin_id, destination_id | None, time_limit, grid_size, grid_2d, checkpoints
    """
    cfg = DIFFICULTY_CONFIG[difficulty]
    grid_size = cfg["grid_size"]
    n_checkpoints = random.randint(*cfg["checkpoint_count"])
    obstacle_ratio = cfg["obstacle_ratio"]

    max_attempts = 50
    for _attempt in range(max_attempts):
        # ── 1. Create grid and place obstacles ──
        grid: list[list[str]] = [["empty"] * grid_size for _ in range(grid_size)]

        # Place obstacles randomly
        total_cells = grid_size * grid_size
        n_obstacles = int(total_cells * obstacle_ratio)

        all_positions = [(r, c) for r in range(grid_size) for c in range(grid_size)]
        random.shuffle(all_positions)

        obstacles_placed = 0
        for r, c in all_positions:
            if obstacles_placed >= n_obstacles:
                break
            grid[r][c] = "blocked"
            # Quick check: still connected?
            if _ensure_connected(grid, grid_size):
                obstacles_placed += 1
            else:
                grid[r][c] = "empty"  # Revert

        # ── 2. Collect available (non-blocked) positions ──
        available = [(r, c) for r in range(grid_size) for c in range(grid_size) if grid[r][c] != "blocked"]
        if len(available) < n_checkpoints + 2:
            continue  # Retry

        random.shuffle(available)

        # ── 3. Place checkpoints (including origin and optionally destination) ──
        # Pick origin
        origin_pos = available[0]
        grid[origin_pos[0]][origin_pos[1]] = "origin"

        # Pick destination for open mode (farthest from origin among candidates)
        dest_pos = None
        if mode == GameMode.OPEN:
            # Choose from remaining available spots, pick one that's reasonably far
            candidates = available[1:min(len(available), 20)]
            best_dist = -1
            for pos in candidates:
                d = abs(pos[0] - origin_pos[0]) + abs(pos[1] - origin_pos[1])
                if d > best_dist:
                    best_dist = d
                    dest_pos = pos
            grid[dest_pos[0]][dest_pos[1]] = "destination"

        # Place checkpoint nodes (with minimum spacing constraint)
        checkpoint_positions = []
        used = {origin_pos}
        if dest_pos:
            used.add(dest_pos)

        min_spacing = cfg["min_cp_spacing"]

        def _respects_spacing(pos: tuple[int, int], placed: list[tuple[int, int]], min_d: int) -> bool:
            """Check if pos is at least min_d Manhattan distance from all placed checkpoints."""
            for p in placed:
                if abs(pos[0] - p[0]) + abs(pos[1] - p[1]) < min_d:
                    return False
            return True

        # Also enforce spacing from origin and destination
        spacing_anchors = [origin_pos]
        if dest_pos:
            spacing_anchors.append(dest_pos)

        for pos in available[1:]:
            if len(checkpoint_positions) >= n_checkpoints:
                break
            if pos in used:
                continue
            if not _respects_spacing(pos, spacing_anchors + checkpoint_positions, min_spacing):
                continue
            checkpoint_positions.append(pos)
            used.add(pos)
            grid[pos[0]][pos[1]] = "checkpoint"

        # If spacing constraint was too strict, relax and fill remaining checkpoints
        if len(checkpoint_positions) < n_checkpoints:
            for pos in available[1:]:
                if len(checkpoint_positions) >= n_checkpoints:
                    break
                if pos in used:
                    continue
                checkpoint_positions.append(pos)
                used.add(pos)
                grid[pos[0]][pos[1]] = "checkpoint"

        if len(checkpoint_positions) < n_checkpoints:
            continue  # Retry

        # ── 4. Verify puzzle is solvable under actual game rules ──
        # The player cannot re-visit checkpoints, so we must verify that
        # there exists an ordering where consecutive checkpoints are
        # reachable without crossing any other checkpoint.
        all_reachable = True
        for cp in checkpoint_positions:
            if _bfs_shortest_path(grid, origin_pos, cp, grid_size) < 0:
                all_reachable = False
                break
        if dest_pos and _bfs_shortest_path(grid, origin_pos, dest_pos, grid_size) < 0:
            all_reachable = False
        if not all_reachable:
            continue  # Retry

        if not _is_puzzle_solvable(grid, grid_size, origin_pos, dest_pos, checkpoint_positions, mode):
            continue  # Retry — no valid ordering exists

        # ── 5. Build nodes and edges ──
        labels = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ")

        # Assign node IDs to all non-blocked cells (needed for pathfinding)
        node_id_counter = 0
        cell_to_node_id: dict[tuple[int, int], int] = {}
        nodes: list[Node] = []
        checkpoints_info: list[dict] = []

        # First: create nodes for origin, destination, and checkpoints
        # Origin
        origin_node = Node(
            id=node_id_counter, x=origin_pos[1], y=origin_pos[0],
            label="S", is_origin=True
        )
        nodes.append(origin_node)
        cell_to_node_id[origin_pos] = node_id_counter
        checkpoints_info.append({
            "node_id": node_id_counter, "row": origin_pos[0],
            "col": origin_pos[1], "label": "S", "type": "origin"
        })
        origin_id = node_id_counter
        node_id_counter += 1

        # Destination
        destination_id = None
        if dest_pos:
            dest_node = Node(
                id=node_id_counter, x=dest_pos[1], y=dest_pos[0],
                label="E", is_destination=True
            )
            nodes.append(dest_node)
            cell_to_node_id[dest_pos] = node_id_counter
            checkpoints_info.append({
                "node_id": node_id_counter, "row": dest_pos[0],
                "col": dest_pos[1], "label": "E", "type": "destination"
            })
            destination_id = node_id_counter
            node_id_counter += 1

        # Checkpoints
        for i, pos in enumerate(checkpoint_positions):
            label = labels[i] if i < len(labels) else str(i)
            cp_node = Node(
                id=node_id_counter, x=pos[1], y=pos[0], label=label
            )
            nodes.append(cp_node)
            cell_to_node_id[pos] = node_id_counter
            checkpoints_info.append({
                "node_id": node_id_counter, "row": pos[0],
                "col": pos[1], "label": label, "type": "checkpoint"
            })
            node_id_counter += 1

        # Remaining empty cells (passable but not checkpoints)
        for r in range(grid_size):
            for c in range(grid_size):
                if grid[r][c] == "empty" and (r, c) not in cell_to_node_id:
                    empty_node = Node(
                        id=node_id_counter, x=c, y=r, label=""
                    )
                    nodes.append(empty_node)
                    cell_to_node_id[(r, c)] = node_id_counter
                    node_id_counter += 1

        # Build edges: 4-directional adjacency between non-blocked cells
        edges: list[Edge] = []
        edge_set: set[tuple[int, int]] = set()

        for r in range(grid_size):
            for c in range(grid_size):
                if grid[r][c] == "blocked":
                    continue
                src_id = cell_to_node_id[(r, c)]
                for dr, dc in DIRS:
                    nr, nc = r + dr, c + dc
                    if 0 <= nr < grid_size and 0 <= nc < grid_size and grid[nr][nc] != "blocked":
                        tgt_id = cell_to_node_id[(nr, nc)]
                        edge_key = (min(src_id, tgt_id), max(src_id, tgt_id))
                        if edge_key not in edge_set:
                            edge_set.add(edge_key)
                            weight = 1.0
                            if cfg["weighted"]:
                                # Moderate range to keep optimal cost manageable
                                weight = round(random.uniform(1.0, 2.0), 1)
                            edges.append(Edge(
                                source=src_id, target=tgt_id, weight=weight
                            ))

        # Convert grid to 2D string array for frontend
        grid_2d = [[grid[r][c] for c in range(grid_size)] for r in range(grid_size)]

        return nodes, edges, origin_id, destination_id, cfg["time_limit"], grid_size, grid_2d, checkpoints_info

    # If we exhausted all attempts, return a simple fallback
    raise RuntimeError("Failed to generate a valid grid puzzle after maximum attempts.")
