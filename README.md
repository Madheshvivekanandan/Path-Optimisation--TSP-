# Path Optimiser (TSP) 🚀

A grid-based puzzle game inspired by the **Travelling Salesman Problem (TSP)**. The player must find the shortest route through every checkpoint on the grid — against the clock, and against a mathematically proven optimal solution computed in real time by the server.

---

## 🎯 Objective

| Mode | Goal |
|---|---|
| **Closed Loop** | Start at **S**, visit every checkpoint (A, B, C…), return to **S** |
| **Open Path** | Start at **S**, visit every checkpoint, finish at **E** |

Movement is grid-based — only 4-directional steps (up/down/left/right) between adjacent non-blocked cells. **Visited checkpoints become obstacles** for the remainder of your route, so order matters.

---

## 🏗️ Architecture

```
Browser (Vanilla JS + CSS)
        │  HTTP / JSON
        ▼
   Nginx  :3000          ← reverse proxy
        │
        ▼
  FastAPI  :8000         ← Python 3.11, uvicorn
  ┌─────────────────────────────────────┐
  │  graph_generator.py  — puzzle gen   │
  │  tsp_solver.py       — Held-Karp    │
  │  game.py             — API routes   │
  │  models.py           — Pydantic v2  │
  └─────────────────────────────────────┘
        │
   Docker Compose (two containers: backend + frontend)
```

| Layer | Technology |
|---|---|
| Backend | FastAPI, Python 3.11, Pydantic v2, uvicorn |
| Solver | Held-Karp bitmask DP + Dijkstra (pure Python) |
| Frontend | Vanilla JS (DOM-based grid), CSS3 keyframe animations |
| Serving | Nginx Alpine (static files + API proxy) |
| Container | Docker Compose |

---

## 🧩 Game Generation Pipeline

Every new game goes through a multi-stage pipeline inside `graph_generator.py`. Up to **50 random attempts** are made; each attempt is thrown away if it fails any of the solvability or cost guards below.

### Stage 1 — Grid & Obstacle Placement

A blank `grid_size × grid_size` grid is created. Obstacles are placed one at a time in a random order. After each placement the grid is tested for **full connectivity** using BFS (`_ensure_connected`). If placing an obstacle would disconnect any passable cell from the rest, it is immediately reverted. This guarantees:

> *Every non-blocked cell is reachable from every other non-blocked cell at all times.*

### Stage 2 — Checkpoint Placement

The **origin (S)** is placed first. In Open Path mode the **destination (E)** is chosen as the available cell with the highest Manhattan distance from the origin (among the first 20 candidates), ensuring a non-trivial end point.

Remaining **checkpoints (A, B, C…)** are placed with a **minimum spacing constraint** — each new checkpoint must be at least `min_cp_spacing` Manhattan distance from all previously placed checkpoints and from the origin/destination. If spacing is too strict to place the required number, it is relaxed and remaining checkpoints are filled without the constraint.

### Stage 3 — Individual Reachability Check

A plain BFS (`_bfs_shortest_path`) confirms that every checkpoint and the destination can be reached from the origin on the current grid. Any unreachable node causes the whole attempt to be discarded.

### Stage 4 — Game-Rule Solvability Check (Key Guard)

This is the most important layer. The game's core rule is:

> *Once a checkpoint is visited it becomes impassable — future path segments cannot walk through it.*

A naive BFS reachability check (Stage 3) is not enough because it ignores this rule. Stage 4 builds a **checkpoint reachability matrix** (`_build_checkpoint_reachability`) where entry `reach[i][j]` is `True` only if the player can walk from checkpoint *i* to checkpoint *j* **without stepping on any other checkpoint**. This uses `_bfs_avoiding_checkpoints`, a BFS that treats all other checkpoint positions as blocked cells.

Using this matrix, a **bitmask DP** identical to Held-Karp (`_has_hamiltonian_path`) checks whether a Hamiltonian path (or cycle, in Closed Loop mode) through all checkpoints exists:

```
dp[S][v] = True  iff  the player can visit exactly the set S,
                       ending at checkpoint v, obeying the no-revisit rule
```

With at most 13 nodes (11 checkpoints + origin + destination), the state space is $2^{13} = 8{,}192$ — checked in microseconds. If no valid ordering exists the attempt is discarded.

### Stage 5 — Cost Guard (game.py)

After the generator succeeds, `game.py` runs the **full Held-Karp TSP solver** (with weighted Dijkstra) to compute the exact `optimal_cost`. Two final guards are applied:

1. **`optimal_cost == math.inf`** → the puzzle is unsolvable under weighted Dijkstra (e.g. floating-point edge case) → retry.
2. **`optimal_cost > time_limit × 1.5`** → the puzzle is technically solvable but so expensive that even the optimal route couldn't be walked in time → retry.

Up to **20 such retries** are attempted by `game.py` on top of the 50 attempts inside the generator. If all are exhausted a `503` is returned to the client.

### Difficulty Presets

| Setting | Easy | Medium | Hard |
|---|---|---|---|
| Grid size | 7 × 7 | 9 × 9 | 10 × 10 |
| Checkpoints | 4 – 5 | 6 – 8 | 8 – 11 |
| Obstacle ratio | ~15% | ~22% | ~28% |
| Edge weights | Unweighted (1.0) | Weighted (1.0 – 2.0) | Weighted (1.0 – 2.0) |
| Min CP spacing | 2 cells | 2 cells | 2 cells |
| Time limit | 60 s | 90 s | 120 s |

---

## 🧠 TSP Solver — Held-Karp with State-Dependent Distances

The solver lives in `tsp_solver.py` and is the most algorithmically complex part of the project.

### Why standard TSP isn't enough

In a normal TSP the cost between two cities is fixed. Here it isn't — the shortest grid path from checkpoint A to B depends on **which checkpoints have already been visited**, because visited checkpoints block the route. This makes the distance function **state-dependent**.

### Dijkstra with Forbidden Sets

For every pair of checkpoints `(u, v)` and every possible visited bitmask `S`, the solver calls:

```python
_dijkstra_avoiding(adj, u_node_id, v_node_id, forbidden_ids)
```

`forbidden_ids` is the set of node IDs for all checkpoints already in `S` (excluding `u` itself). Standard Dijkstra runs over the full grid adjacency list but skips any node in `forbidden_ids`. Results are **cached** by `(u_idx, v_idx, forbidden_mask)` to avoid redundant computation across DP states.

### Held-Karp Bitmask DP

```
dp[S][v] = minimum cost to have visited exactly the checkpoints in set S,
            currently standing at checkpoint v
```

Base case: `dp[{start}][start] = 0`

Transition:
```
for each S, for each u in S, for each v not in S:
    dp[S | {v}][v] = min(dp[S | {v}][v],  dp[S][u] + dist(u→v, S))
```

**Closed loop** closes back to origin after all checkpoints are visited.  
**Open path** reads off `dp[ALL][destination]` directly.

**Complexity:** $O(2^n \cdot n^2 \cdot E \log V)$ where $n \leq 13$, $E$ = grid edges, $V$ = grid cells.

### Path Reconstruction

`solve_tsp_cycle_with_path` / `solve_tsp_path_with_path` additionally track a `parent` dict during the DP:

```
parent[(S, v)] = (prev_S, u)   # we arrived at v from u with mask prev_S
```

After the DP, backtracking through `parent` yields the optimal **checkpoint visit order**. Then `_dijkstra_path_avoiding` (Dijkstra with a `prev` chain) is called for each consecutive checkpoint pair to get the full **grid-cell-by-grid-cell** path. Segments are concatenated (deduplicating junction nodes) into a single `list[int]` of node IDs — the `optimal_path` returned to the frontend for animated replay.

---

## 🎮 Gameplay & Frontend

### Interaction Model

- **Click / tap** any passable cell adjacent to the path head to extend the route.
- Non-adjacent or already-visited checkpoint cells flash with an invalid animation and are rejected.
- **Undo** removes the last step; **Clear** resets to the origin only.
- **Submit** sends the path to the backend for validation and scoring.

### Animations (CSS3 + Vanilla JS)

| Animation | Trigger | CSS class / keyframe |
|---|---|---|
| Grid cell entrance stagger | On render | `cell-enter` + inline `animation-delay` |
| Checkpoint pulse on reveal | On render | `cell-checkpoint-pulse` + `cp-pulse` |
| Cell pop bounce | On path extend | `cell-pop` |
| Checkpoint collect ripple | First time a CP is visited | `.collect-ripple` element + `ripple-out` |
| Cell shrink on undo | On undo | `cell-undo` |
| Connector slide-in | On path extend | `connector-h` / `connector-v` |
| Timer tick bounce | Every second | `timer-tick` |
| Invalid cell flash | On rejected click | `invalid-flash` + `shake` |
| Path shimmer during submit | During API call | `path-shimmer` on `.validating` board |
| Submit spinner | During API call | `.btn-spinner` + `spin` |
| Score count-up | On result modal | `animateCount()` — rAF ease-out cubic |
| Efficiency bar fill | On result modal | CSS `transition: width 1s` |
| Optimal path replay | On "Show Optimal Path" | Step-loop with 160 ms/cell, gold scheme |

### Optimal Path Replay

When a player finishes but not optimally, the result modal shows the **Route Efficiency** bar (your cost vs optimal cost as a percentage) and a **"🗺 Show Optimal Path"** button. Clicking it:

1. Closes the modal and shows the **Replay Banner** (your cost / optimal cost side by side).
2. Clears player path visuals and marks the grid board with `replay-active` (gold border glow).
3. Animates through every cell in `optimal_path` at 160 ms per step:
   - Current cell → `optimal-head` (bright gold)
   - Previous cells → `optimal-trail` (muted gold)
   - Checkpoint cells → `optimal-checkpoint` (green ring)
   - Connectors drawn in gold between consecutive cells
   - Collect-ripple fires on each checkpoint
4. **"Got it →"** dismisses the replay and restores the grid to the player's own path.

---

## 📡 API Reference

All endpoints are prefixed `/api`.

### `POST /api/game/new`
Start a new game.

**Request body:**
```json
{ "difficulty": "easy" | "medium" | "hard",
  "mode": "closed" | "open" }
```

**Response:** Full `GameStateResponse` including `nodes`, `edges`, `grid` (2D string array), `checkpoints`, `time_limit`, `grid_size`, `origin`, `destination`.

---

### `GET /api/game/{game_id}`
Retrieve the current state of an existing game.

---

### `POST /api/game/{game_id}/validate`
Submit a path for validation and scoring.

**Request body:**
```json
{ "path": [0, 1, 5, 6, 12, ...] }   // ordered list of node IDs
```

**Response:**
```json
{
  "valid": true,
  "all_visited": true,
  "path_cost": 18.3,
  "optimal_cost": 14.1,
  "optimal_path": [0, 1, 2, ...],   // full grid path, empty if player was optimal
  "score": {
    "base": 1000,
    "efficiency_bonus": 770,
    "time_bonus": 312,
    "total": 2082,
    "is_optimal": false
  },
  "message": "✅ All checkpoints visited!"
}
```

**Validation checks (in order):**
1. Path starts at origin node.
2. Closed-loop path ends at origin; open path ends at destination.
3. Every consecutive pair of node IDs is connected by a grid edge (no teleporting).
4. All checkpoint node IDs appear in the path.

---

### `GET /api/health`
Health check — returns `{"status": "ok"}`.

---

## 📊 Scoring

$$\text{Total} = \underbrace{1000}_{\text{base}} + \underbrace{\left\lfloor 1000 \times \frac{\text{optimal\_cost}}{\text{player\_cost}} \right\rfloor}_{\text{efficiency}} + \underbrace{\left\lfloor 500 \times \frac{t_{\text{remaining}}}{t_{\text{limit}}} \right\rfloor}_{\text{time bonus}}$$

| Component | Max | Notes |
|---|---|---|
| Base | 1 000 | Awarded for completing all checkpoints |
| Efficiency Bonus | 1 000 | 1 000 × (optimal ÷ player); capped at 1 000 |
| Time Bonus | 500 | 500 × (remaining ÷ limit) |
| **Maximum** | **2 500** | Only achievable with the optimal route and fast completion |

If the player's path cost equals `optimal_cost` (within 0.01 tolerance) the result is marked `is_optimal: true`, confetti fires, and no replay is offered.

---

## 🗂️ Project Structure

```
/
├── docker-compose.yml
├── README.md
├── backend/
│   ├── Dockerfile
│   ├── main.py             # FastAPI app entry point, CORS, health check
│   ├── game.py             # /api/game routes (new, get, validate)
│   ├── graph_generator.py  # Grid generation + all solvability guards
│   ├── tsp_solver.py       # Held-Karp DP + Dijkstra path reconstruction
│   ├── models.py           # Pydantic v2 models (GameState, ValidationResponse…)
│   └── requirements.txt
└── frontend/
    ├── Dockerfile
    ├── nginx.conf          # Reverse proxy: / → static, /api → :8000
    ├── index.html          # Game shell + modal + replay banner markup
    ├── style.css           # All styles + CSS3 keyframe animations
    └── app.js              # Game engine, grid renderer, replay system
```

---

## 🚀 Getting Started

### Prerequisites
- [Docker Desktop](https://www.docker.com/products/docker-desktop/)

### Run

```bash
git clone https://github.com/Madheshvivekanandan/Path-Optimisation--TSP-.git
cd Path-Optimisation--TSP-
docker compose up --build
```

Open **http://localhost:3000** in your browser.

### Local Development (without Docker)

**Backend:**
```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```
Interactive API docs: **http://localhost:8000/docs**

**Frontend:**  
Open `frontend/index.html` directly in a browser, or serve with any static server. Update the `API` constant in `app.js` to point to `http://localhost:8000` if running outside Nginx.

---

## 🔬 Complexity Summary

| Operation | Complexity | Notes |
|---|---|---|
| Grid generation | $O(G^2)$ per attempt | $G$ = grid side length |
| BFS connectivity check | $O(G^2)$ | Per obstacle placement |
| Hamiltonian path check (gen) | $O(2^n \cdot n^2)$ | $n \leq 13$ |
| Dijkstra (per CP pair per mask) | $O(E \log V)$ | Cached; $E \leq 2G^2$, $V \leq G^2$ |
| Held-Karp DP (solver) | $O(2^n \cdot n^2 \cdot E \log V)$ | $n \leq 13$, practical < 1 s |
| Path reconstruction | $O(n \cdot E \log V)$ | One Dijkstra per CP segment |
