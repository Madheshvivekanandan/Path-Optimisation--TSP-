"""
Held-Karp exact TSP solver.

Uses dynamic programming with bitmask subsets.
Time  : O(n² × 2ⁿ)   — feasible for n ≤ 15
Space : O(n × 2ⁿ)
"""

from __future__ import annotations

import math
from typing import Optional


def _build_dist_matrix(
    node_ids: list[int],
    edges: list[dict],
) -> tuple[list[list[float]], dict[int, int]]:
    """Build a distance matrix from the edge list.

    Returns
    -------
    dist : list[list[float]]
        dist[i][j] = weight of edge between internal indices i and j.
        math.inf if no direct edge exists.
    id_to_idx : dict[int, int]
        Mapping from external node id → internal matrix index.
    """
    n = len(node_ids)
    id_to_idx = {nid: i for i, nid in enumerate(node_ids)}
    dist = [[math.inf] * n for _ in range(n)]

    for i in range(n):
        dist[i][i] = 0.0

    for e in edges:
        s, t, w, blk = e["source"], e["target"], e["weight"], e.get("blocked", False)
        if blk:
            continue
        if s in id_to_idx and t in id_to_idx:
            si, ti = id_to_idx[s], id_to_idx[t]
            dist[si][ti] = w
            dist[ti][si] = w          # Undirected graph

    return dist, id_to_idx


# ── Closed-loop TSP (Hamiltonian cycle) ───────────────────────────────

def solve_tsp_cycle(
    node_ids: list[int],
    edges: list[dict],
    origin_id: int,
) -> float:
    """Return the cost of the shortest Hamiltonian **cycle** starting
    and ending at *origin_id*, visiting every node exactly once.

    Returns math.inf if no valid cycle exists.
    """
    dist, id_to_idx = _build_dist_matrix(node_ids, edges)
    n = len(node_ids)
    start = id_to_idx[origin_id]

    if n <= 1:
        return 0.0

    ALL = (1 << n) - 1
    INF = math.inf

    # dp[S][i] = min cost to reach node i having visited exactly the
    #            set of nodes represented by bitmask S, starting from `start`.
    dp = [[INF] * n for _ in range(1 << n)]
    dp[1 << start][start] = 0.0

    for S in range(1 << n):
        for u in range(n):
            if dp[S][u] == INF:
                continue
            if not (S & (1 << u)):
                continue
            for v in range(n):
                if S & (1 << v):
                    continue                   # Already visited
                if dist[u][v] == INF:
                    continue                   # No edge
                nS = S | (1 << v)
                cost = dp[S][u] + dist[u][v]
                if cost < dp[nS][v]:
                    dp[nS][v] = cost

    # Close the loop: return to start
    best = INF
    for u in range(n):
        if u == start:
            continue
        if dp[ALL][u] + dist[u][start] < best:
            best = dp[ALL][u] + dist[u][start]

    return best


# ── Open-path TSP (Hamiltonian path) ─────────────────────────────────

def solve_tsp_path(
    node_ids: list[int],
    edges: list[dict],
    origin_id: int,
    destination_id: int,
) -> float:
    """Return the cost of the shortest Hamiltonian **path** from
    *origin_id* to *destination_id*, visiting every node exactly once.

    Returns math.inf if no valid path exists.
    """
    dist, id_to_idx = _build_dist_matrix(node_ids, edges)
    n = len(node_ids)
    start = id_to_idx[origin_id]
    end = id_to_idx[destination_id]

    if n <= 1:
        return 0.0

    ALL = (1 << n) - 1
    INF = math.inf

    dp = [[INF] * n for _ in range(1 << n)]
    dp[1 << start][start] = 0.0

    for S in range(1 << n):
        for u in range(n):
            if dp[S][u] == INF:
                continue
            if not (S & (1 << u)):
                continue
            for v in range(n):
                if S & (1 << v):
                    continue
                if dist[u][v] == INF:
                    continue
                nS = S | (1 << v)
                cost = dp[S][u] + dist[u][v]
                if cost < dp[nS][v]:
                    dp[nS][v] = cost

    return dp[ALL][end]


# ── Convenience: compute player path cost ────────────────────────────

def compute_path_cost(
    path: list[int],
    edges: list[dict],
) -> Optional[float]:
    """Compute the total cost of a path given as ordered node ids.

    Returns None if any consecutive pair lacks a valid (unblocked) edge.
    """
    if len(path) < 2:
        return 0.0

    # Build a quick lookup: (min_id, max_id) → weight
    edge_map: dict[tuple[int, int], float] = {}
    for e in edges:
        if e.get("blocked", False):
            continue
        key = (min(e["source"], e["target"]), max(e["source"], e["target"]))
        edge_map[key] = e["weight"]

    total = 0.0
    for i in range(len(path) - 1):
        key = (min(path[i], path[i + 1]), max(path[i], path[i + 1]))
        if key not in edge_map:
            return None          # Invalid edge
        total += edge_map[key]
    return round(total, 2)
