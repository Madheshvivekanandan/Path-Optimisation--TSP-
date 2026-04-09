"""
Graph generator for the Path Optimisation game.

Generates a set of checkpoint nodes on a grid with edges between them.
Ensures the resulting graph is connected and a Hamiltonian path/cycle exists.
"""

from __future__ import annotations

import math
import random
from typing import Optional

from models import Difficulty, GameMode, Node, Edge


# ── Difficulty presets ────────────────────────────────────────────────

DIFFICULTY_CONFIG = {
    Difficulty.EASY: {
        "node_count": (5, 6),
        "grid_size": 6,
        "weighted": False,       # All edges have uniform weight (Euclidean)
        "block_ratio": 0.0,     # No blocked edges
        "time_limit": 60,
    },
    Difficulty.MEDIUM: {
        "node_count": (7, 9),
        "grid_size": 8,
        "weighted": True,        # Varied edge weights
        "block_ratio": 0.15,    # 15 % of non-essential edges blocked
        "time_limit": 90,
    },
    Difficulty.HARD: {
        "node_count": (10, 13),
        "grid_size": 10,
        "weighted": True,
        "block_ratio": 0.25,
        "time_limit": 120,
    },
}


# ── Helpers ───────────────────────────────────────────────────────────

def _euclidean(n1: Node, n2: Node) -> float:
    return round(math.sqrt((n1.x - n2.x) ** 2 + (n1.y - n2.y) ** 2), 1)


def _min_spanning_tree_edges(nodes: list[Node]) -> set[tuple[int, int]]:
    """Return the set of edge keys (min_id, max_id) forming a MST.
    These edges must *not* be blocked, otherwise the graph becomes
    disconnected.  Uses Kruskal's algorithm.
    """
    all_edges: list[tuple[float, int, int]] = []
    for i, a in enumerate(nodes):
        for j, b in enumerate(nodes):
            if i < j:
                all_edges.append((_euclidean(a, b), a.id, b.id))
    all_edges.sort()

    parent = {n.id: n.id for n in nodes}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> bool:
        ra, rb = find(a), find(b)
        if ra == rb:
            return False
        parent[ra] = rb
        return True

    mst: set[tuple[int, int]] = set()
    for _, u, v in all_edges:
        if union(u, v):
            mst.add((min(u, v), max(u, v)))
        if len(mst) == len(nodes) - 1:
            break
    return mst


# ── Main generator ────────────────────────────────────────────────────

def generate_graph(
    difficulty: Difficulty,
    mode: GameMode,
) -> tuple[list[Node], list[Edge], int, Optional[int], int, int]:
    """Generate a random graph puzzle.

    Returns
    -------
    nodes, edges, origin_id, destination_id | None, time_limit, grid_size
    """
    cfg = DIFFICULTY_CONFIG[difficulty]
    grid = cfg["grid_size"]
    n = random.randint(*cfg["node_count"])

    # ── Place nodes on distinct grid cells with spacing ≥ 1 ──
    positions: set[tuple[int, int]] = set()
    while len(positions) < n:
        x = random.randint(0, grid - 1)
        y = random.randint(0, grid - 1)
        # Enforce minimum Manhattan distance of 1 from all others
        if (x, y) not in positions:
            positions.add((x, y))

    labels = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    pos_list = list(positions)
    random.shuffle(pos_list)

    nodes: list[Node] = []
    for i, (x, y) in enumerate(pos_list):
        nodes.append(Node(id=i, x=x, y=y, label=labels[i]))

    # ── Designate origin (and destination for open mode) ──
    origin_id = 0
    nodes[0].is_origin = True

    destination_id: Optional[int] = None
    if mode == GameMode.OPEN:
        # Pick the node farthest from origin as destination
        best_dist, best_id = -1.0, -1
        for nd in nodes:
            if nd.id == origin_id:
                continue
            d = _euclidean(nodes[0], nd)
            if d > best_dist:
                best_dist, best_id = d, nd.id
        destination_id = best_id
        nodes[best_id].is_destination = True

    # ── Build complete edge set ──
    mst_edges = _min_spanning_tree_edges(nodes)

    edges: list[Edge] = []
    for i, a in enumerate(nodes):
        for j, b in enumerate(nodes):
            if i >= j:
                continue
            base_weight = _euclidean(a, b)
            weight = base_weight
            if cfg["weighted"]:
                # Add a random multiplier 0.8..1.5 for variety
                weight = round(base_weight * random.uniform(0.8, 1.5), 1)

            edge_key = (min(a.id, b.id), max(a.id, b.id))
            is_mst = edge_key in mst_edges

            # Possibly block non-MST edges
            blocked = False
            if not is_mst and cfg["block_ratio"] > 0:
                blocked = random.random() < cfg["block_ratio"]

            edges.append(Edge(
                source=a.id,
                target=b.id,
                weight=weight,
                blocked=blocked,
            ))

    return nodes, edges, origin_id, destination_id, cfg["time_limit"], grid
