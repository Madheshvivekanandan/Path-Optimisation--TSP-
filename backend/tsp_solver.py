"""
Held-Karp exact TSP solver for grid-based path optimisation.

Respects the game rule that visited checkpoints block the grid path:
the shortest path from checkpoint A to B depends on which other
checkpoints have already been visited (and thus become impassable).

Uses Dijkstra with dynamic forbidden sets + DP bitmask.

Time  : O(2ⁿ × n² × E log V)  — feasible for n ≤ 13, grid ≤ 10×10
Space : O(n × 2ⁿ)
"""

from __future__ import annotations

import math
import heapq
from typing import Optional


def _build_adjacency(edges: list[dict]) -> dict[int, list[tuple[int, float]]]:
    """Build adjacency list from edges (all grid edges, not just between checkpoints)."""
    adj: dict[int, list[tuple[int, float]]] = {}
    for e in edges:
        s, t, w, blk = e["source"], e["target"], e["weight"], e.get("blocked", False)
        if blk:
            continue
        if s not in adj:
            adj[s] = []
        if t not in adj:
            adj[t] = []
        adj[s].append((t, w))
        adj[t].append((s, w))
    return adj


def _dijkstra_avoiding(
    adj: dict[int, list[tuple[int, float]]],
    start: int,
    target: int,
    forbidden: frozenset[int],
) -> float:
    """Dijkstra shortest path cost from start to target, treating `forbidden`
    node ids as impassable (except start and target themselves).

    Returns math.inf if unreachable.
    """
    if start == target:
        return 0.0
    dist: dict[int, float] = {start: 0.0}
    heap = [(0.0, start)]
    while heap:
        d, u = heapq.heappop(heap)
        if u == target:
            return d
        if d > dist.get(u, math.inf):
            continue
        for v, w in adj.get(u, []):
            if v in forbidden and v != target:
                continue
            nd = d + w
            if nd < dist.get(v, math.inf):
                dist[v] = nd
                heapq.heappush(heap, (nd, v))
    return math.inf


def _dijkstra_path_avoiding(
    adj: dict[int, list[tuple[int, float]]],
    start: int,
    target: int,
    forbidden: frozenset[int],
) -> list[int]:
    """Dijkstra shortest path (as ordered node list) from start to target,
    avoiding `forbidden` nodes (except start and target themselves).

    Returns empty list if unreachable.
    """
    if start == target:
        return [start]
    dist: dict[int, float] = {start: 0.0}
    prev: dict[int, int] = {}
    heap = [(0.0, start)]
    while heap:
        d, u = heapq.heappop(heap)
        if u == target:
            # Reconstruct path
            path: list[int] = []
            cur = target
            while cur in prev:
                path.append(cur)
                cur = prev[cur]
            path.append(start)
            return list(reversed(path))
        if d > dist.get(u, math.inf):
            continue
        for v, w in adj.get(u, []):
            if v in forbidden and v != target:
                continue
            nd = d + w
            if nd < dist.get(v, math.inf):
                dist[v] = nd
                prev[v] = u
                heapq.heappush(heap, (nd, v))
    return []


# ── Closed-loop TSP (Hamiltonian cycle visiting all checkpoints) ──────

def solve_tsp_cycle(
    checkpoint_ids: list[int],
    edges: list[dict],
    origin_id: int,
) -> float:
    """Return the cost of the shortest cycle starting and ending at origin_id,
    visiting every checkpoint exactly once.

    Visited checkpoints block the grid path, so distances are state-dependent.
    Returns math.inf if no valid cycle exists.
    """
    adj = _build_adjacency(edges)
    n = len(checkpoint_ids)
    id_to_idx = {nid: i for i, nid in enumerate(checkpoint_ids)}
    start = id_to_idx[origin_id]

    if n <= 1:
        return 0.0

    ALL = (1 << n) - 1
    INF = math.inf

    # Cache: (from_idx, to_idx, forbidden_mask) → distance
    _dist_cache: dict[tuple[int, int, int], float] = {}

    def get_dist(u_idx: int, v_idx: int, visited_mask: int) -> float:
        """Get shortest path from checkpoint u to checkpoint v,
        with all checkpoints in visited_mask (except u) acting as obstacles."""
        # Forbidden = all checkpoint node ids in visited_mask, except u and v
        forbidden_mask = visited_mask & ~(1 << u_idx)  # u is current pos, not blocked
        cache_key = (u_idx, v_idx, forbidden_mask)
        if cache_key in _dist_cache:
            return _dist_cache[cache_key]

        forbidden_ids = frozenset(
            checkpoint_ids[k] for k in range(n)
            if (forbidden_mask & (1 << k)) and k != v_idx
        )
        d = _dijkstra_avoiding(adj, checkpoint_ids[u_idx], checkpoint_ids[v_idx], forbidden_ids)
        _dist_cache[cache_key] = d
        return d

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
                d = get_dist(u, v, S)
                if d == INF:
                    continue
                nS = S | (1 << v)
                cost = dp[S][u] + d
                if cost < dp[nS][v]:
                    dp[nS][v] = cost

    # Close the loop: return to start from any last node
    best = INF
    for u in range(n):
        if u == start:
            continue
        d = get_dist(u, start, ALL & ~(1 << start))
        if dp[ALL][u] + d < best:
            best = dp[ALL][u] + d

    return best


# ── Open-path TSP (Hamiltonian path visiting all checkpoints) ─────────

def solve_tsp_path(
    checkpoint_ids: list[int],
    edges: list[dict],
    origin_id: int,
    destination_id: int,
) -> float:
    """Return the cost of the shortest path from origin to destination,
    visiting every checkpoint exactly once.

    Visited checkpoints block the grid path, so distances are state-dependent.
    Returns math.inf if no valid path exists.
    """
    adj = _build_adjacency(edges)
    n = len(checkpoint_ids)
    id_to_idx = {nid: i for i, nid in enumerate(checkpoint_ids)}
    start = id_to_idx[origin_id]
    end = id_to_idx[destination_id]

    if n <= 1:
        return 0.0

    ALL = (1 << n) - 1
    INF = math.inf

    _dist_cache: dict[tuple[int, int, int], float] = {}

    def get_dist(u_idx: int, v_idx: int, visited_mask: int) -> float:
        forbidden_mask = visited_mask & ~(1 << u_idx)
        cache_key = (u_idx, v_idx, forbidden_mask)
        if cache_key in _dist_cache:
            return _dist_cache[cache_key]

        forbidden_ids = frozenset(
            checkpoint_ids[k] for k in range(n)
            if (forbidden_mask & (1 << k)) and k != v_idx
        )
        d = _dijkstra_avoiding(adj, checkpoint_ids[u_idx], checkpoint_ids[v_idx], forbidden_ids)
        _dist_cache[cache_key] = d
        return d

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
                d = get_dist(u, v, S)
                if d == INF:
                    continue
                nS = S | (1 << v)
                cost = dp[S][u] + d
                if cost < dp[nS][v]:
                    dp[nS][v] = cost

    return dp[ALL][end]


def _reconstruct_full_grid_path(
    checkpoint_order: list[int],   # Ordered checkpoint node IDs (includes origin + dest/origin at end)
    adj: dict[int, list[tuple[int, float]]],
    checkpoint_ids: list[int],
) -> list[int]:
    """Given an ordered sequence of checkpoints to visit, reconstruct the full
    grid-cell-by-cell path using Dijkstra between consecutive checkpoints,
    each time avoiding all checkpoints that have already been visited.
    """
    cp_set = set(checkpoint_ids)
    full_path: list[int] = []
    visited_so_far: set[int] = set()

    for i in range(len(checkpoint_order) - 1):
        src = checkpoint_order[i]
        dst = checkpoint_order[i + 1]
        # Forbidden = already visited checkpoints except current src
        forbidden = frozenset((visited_so_far | cp_set) - {src, dst})
        segment = _dijkstra_path_avoiding(adj, src, dst, forbidden)
        if not segment:
            return []  # Shouldn't happen if puzzle is solvable
        if full_path:
            # Avoid duplicating junction node
            full_path.extend(segment[1:])
        else:
            full_path.extend(segment)
        visited_so_far.add(src)

    return full_path


def solve_tsp_cycle_with_path(
    checkpoint_ids: list[int],
    edges: list[dict],
    origin_id: int,
) -> tuple[float, list[int]]:
    """Like solve_tsp_cycle but also returns the full grid-cell path.

    Returns (optimal_cost, full_node_path). Path is empty if unsolvable.
    """
    adj = _build_adjacency(edges)
    n = len(checkpoint_ids)
    id_to_idx = {nid: i for i, nid in enumerate(checkpoint_ids)}
    start = id_to_idx[origin_id]

    if n <= 1:
        return 0.0, [origin_id]

    ALL = (1 << n) - 1
    INF = math.inf

    _dist_cache: dict[tuple[int, int, int], float] = {}

    def get_dist(u_idx: int, v_idx: int, visited_mask: int) -> float:
        forbidden_mask = visited_mask & ~(1 << u_idx)
        cache_key = (u_idx, v_idx, forbidden_mask)
        if cache_key in _dist_cache:
            return _dist_cache[cache_key]
        forbidden_ids = frozenset(
            checkpoint_ids[k] for k in range(n)
            if (forbidden_mask & (1 << k)) and k != v_idx
        )
        d = _dijkstra_avoiding(adj, checkpoint_ids[u_idx], checkpoint_ids[v_idx], forbidden_ids)
        _dist_cache[cache_key] = d
        return d

    dp = [[INF] * n for _ in range(1 << n)]
    parent: dict[tuple[int, int], tuple[int, int]] = {}  # (S, v) → (prev_S, u)
    dp[1 << start][start] = 0.0

    for S in range(1 << n):
        for u in range(n):
            if dp[S][u] == INF or not (S & (1 << u)):
                continue
            for v in range(n):
                if S & (1 << v):
                    continue
                d = get_dist(u, v, S)
                if d == INF:
                    continue
                nS = S | (1 << v)
                cost = dp[S][u] + d
                if cost < dp[nS][v]:
                    dp[nS][v] = cost
                    parent[(nS, v)] = (S, u)

    best = INF
    last_u = -1
    for u in range(n):
        if u == start:
            continue
        d = get_dist(u, start, ALL & ~(1 << start))
        if dp[ALL][u] + d < best:
            best = dp[ALL][u] + d
            last_u = u

    if best == INF:
        return INF, []

    # Backtrack checkpoint order
    cp_order_idx: list[int] = []
    S, u = ALL, last_u
    while (S, u) in parent:
        cp_order_idx.append(u)
        S, u = parent[(S, u)]
    cp_order_idx.append(start)
    cp_order_idx.reverse()
    cp_order_idx.append(start)  # close the loop

    checkpoint_order = [checkpoint_ids[i] for i in cp_order_idx]
    full_path = _reconstruct_full_grid_path(checkpoint_order, adj, checkpoint_ids)
    return best, full_path


def solve_tsp_path_with_path(
    checkpoint_ids: list[int],
    edges: list[dict],
    origin_id: int,
    destination_id: int,
) -> tuple[float, list[int]]:
    """Like solve_tsp_path but also returns the full grid-cell path.

    Returns (optimal_cost, full_node_path). Path is empty if unsolvable.
    """
    adj = _build_adjacency(edges)
    n = len(checkpoint_ids)
    id_to_idx = {nid: i for i, nid in enumerate(checkpoint_ids)}
    start = id_to_idx[origin_id]
    end = id_to_idx[destination_id]

    if n <= 1:
        return 0.0, [origin_id]

    ALL = (1 << n) - 1
    INF = math.inf

    _dist_cache: dict[tuple[int, int, int], float] = {}

    def get_dist(u_idx: int, v_idx: int, visited_mask: int) -> float:
        forbidden_mask = visited_mask & ~(1 << u_idx)
        cache_key = (u_idx, v_idx, forbidden_mask)
        if cache_key in _dist_cache:
            return _dist_cache[cache_key]
        forbidden_ids = frozenset(
            checkpoint_ids[k] for k in range(n)
            if (forbidden_mask & (1 << k)) and k != v_idx
        )
        d = _dijkstra_avoiding(adj, checkpoint_ids[u_idx], checkpoint_ids[v_idx], forbidden_ids)
        _dist_cache[cache_key] = d
        return d

    dp = [[INF] * n for _ in range(1 << n)]
    parent: dict[tuple[int, int], tuple[int, int]] = {}
    dp[1 << start][start] = 0.0

    for S in range(1 << n):
        for u in range(n):
            if dp[S][u] == INF or not (S & (1 << u)):
                continue
            for v in range(n):
                if S & (1 << v):
                    continue
                d = get_dist(u, v, S)
                if d == INF:
                    continue
                nS = S | (1 << v)
                cost = dp[S][u] + d
                if cost < dp[nS][v]:
                    dp[nS][v] = cost
                    parent[(nS, v)] = (S, u)

    if dp[ALL][end] == INF:
        return INF, []

    # Backtrack checkpoint order
    cp_order_idx: list[int] = []
    S, u = ALL, end
    while (S, u) in parent:
        cp_order_idx.append(u)
        S, u = parent[(S, u)]
    cp_order_idx.append(start)
    cp_order_idx.reverse()

    checkpoint_order = [checkpoint_ids[i] for i in cp_order_idx]
    full_path = _reconstruct_full_grid_path(checkpoint_order, adj, checkpoint_ids)
    return dp[ALL][end], full_path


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
