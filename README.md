# Path Optimiser (TSP) 🚀

A high-performance, grid-based puzzle game inspired by the **Travelling Salesman Problem (TSP)**, "Cut the Rope" routing mechanics, and competitive optimization challenges.

## 🎯 Objective
Find the most efficient path that visits every checkpoint node on the grid.
- **Closed Loop:** Start at the origin, visit all nodes, and return to the origin.
- **Open Path:** Start at the origin, visit all nodes, and end at the designated destination.

---

## 🏗️ Technical Architecture

The game uses a modern decoupled architecture:
- **Backend:** FastAPI (Python) handles graph generation and solving.
- **Algorithm:** Uses the **Held-Karp algorithm** (Dynamic Programming) to calculate the exact optimal solution in $O(n^2 \cdot 2^n)$ time.
- **Frontend:** HTML5 Canvas + Vanilla JavaScript for a high-performance, 60fps interaction layer.
- **Infrastructure:** Docker Compose with Nginx as a reverse proxy.

---

## 🧠 Core Logic

### Graph Generation
To ensure games are challenging but mathematically solvable, the generator follows these steps:
1. **Grid Placement:** Nodes are snapped to a logical grid (up to 10x10) to ensure visual clarity.
2. **Connectivity Guarantee:** The algorithm first calculates a **Minimum Spanning Tree (MST)** using Kruskal's algorithm. These edges are "protected."
3. **Complexity Scaling:**
   - **Easy:** Unweighted edges, no blocking.
   - **Medium:** Weighted edges, 15% of non-essential edges blocked.
   - **Hard:** Weighted edges, 25% of non-essential edges blocked.
4. **Verification:** Every generated puzzle is automatically solved by the backend before being sent to the client. Pokud se nepodaří najít validní cestu (např. kvůli blokování), generátor se pokusí znovu.

### Scoring System
Your final score is calculated using three components:
| Component | Formula | Max Points |
| :--- | :--- | :--- |
| **Base Score** | Awarded for finishing | 1000 |
| **Efficiency Bonus** | $1000 \times \frac{\text{Optimal Cost}}{\text{Player Cost}}$ | 1000 |
| **Time Bonus** | Remaining time weight | 500 |
| **Total** | | **2500** |

---

## 🚀 Getting Started

### Prerequisites
- [Docker Desktop](https://www.docker.com/products/docker-desktop/)

### Installation & Running
1. Clone the repository to your workspace.
2. Open a terminal in the project root.
3. Run the following command:
   ```bash
   docker compose up --build
   ```
4. Open your browser and navigate to: [http://localhost:3000](http://localhost:3000)

---

## 🛠️ Development

### Backend
- Located in `/backend`
- Run locally: `pip install -r requirements.txt && uvicorn main:app --reload`
- API documentation available at `http://localhost:8000/docs`

### Frontend
- Located in `/frontend`
- Served via Nginx in production.
- Uses **Outfit** and **Inter** Google Fonts for premium typography.
