/* ═══════════════════════════════════════════════════════════════════
   Path Optimisation (TSP) — Game Engine
   DOM-based grid renderer, interaction handler, and game state manager
   ═══════════════════════════════════════════════════════════════════ */

const API = '/api/game';

// ── State ────────────────────────────────────────────────────────────
let game = null;            // Server game state
let path = [];              // Player's current path (node ids)
let timerInterval = null;
let timeRemaining = 0;
let lastOptimalPath = [];   // Stored for replay

// ── Derived maps (rebuilt each game) ─────────────────────────────────
let nodeMap = {};           // id → node
let edgeMap = {};           // "min-max" → edge
let adjacency = {};         // id → Set<id>
let posToNodeId = {};       // "row-col" → node id
let nodeIdToPos = {};       // node id → {row, col}
let checkpointIds = new Set();  // Set of checkpoint/origin/destination node ids

// ══════════════════════════════════════════════════════════════════════
//  INITIALISE
// ══════════════════════════════════════════════════════════════════════

document.addEventListener('DOMContentLoaded', () => {
    bindSetupEvents();
    bindGameEvents();
});


// ══════════════════════════════════════════════════════════════════════
//  SETUP PANEL
// ══════════════════════════════════════════════════════════════════════

function bindSetupEvents() {
    document.querySelectorAll('.btn-group').forEach(group => {
        group.querySelectorAll('.btn-option').forEach(btn => {
            btn.addEventListener('click', () => {
                group.querySelectorAll('.btn-option').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
            });
        });
    });

    document.getElementById('startBtn').addEventListener('click', startNewGame);
}

function getSetupValues() {
    const difficulty = document.querySelector('#difficultyGroup .btn-option.active').dataset.value;
    const mode = document.querySelector('#modeGroup .btn-option.active').dataset.value;
    return { difficulty, mode };
}


// ══════════════════════════════════════════════════════════════════════
//  GAME LIFECYCLE
// ══════════════════════════════════════════════════════════════════════

async function startNewGame() {
    const { difficulty, mode } = getSetupValues();
    const startBtn = document.getElementById('startBtn');
    startBtn.textContent = 'Loading…';
    startBtn.disabled = true;

    try {
        const resp = await fetch(`${API}/new`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ difficulty, mode }),
        });
        game = await resp.json();
    } catch (e) {
        alert('Failed to connect to server.');
        startBtn.textContent = 'Start Game';
        startBtn.disabled = false;
        return;
    }

    startBtn.textContent = 'Start Game';
    startBtn.disabled = false;

    // Build lookup maps
    nodeMap = {};
    edgeMap = {};
    adjacency = {};
    posToNodeId = {};
    nodeIdToPos = {};
    checkpointIds = new Set();

    game.nodes.forEach(n => {
        nodeMap[n.id] = n;
        adjacency[n.id] = new Set();
        const posKey = n.y + '-' + n.x;  // y=row, x=col
        posToNodeId[posKey] = n.id;
        nodeIdToPos[n.id] = { row: n.y, col: n.x };
    });

    game.edges.forEach(e => {
        const key = Math.min(e.source, e.target) + '-' + Math.max(e.source, e.target);
        edgeMap[key] = e;
        adjacency[e.source].add(e.target);
        adjacency[e.target].add(e.source);
    });

    // Build checkpoint set
    game.checkpoints.forEach(cp => {
        checkpointIds.add(cp.node_id);
    });

    // Initialise path with origin
    path = [game.origin];

    // UI transition
    document.getElementById('setupPanel').style.display = 'none';
    document.getElementById('gameArea').style.display = '';
    document.getElementById('resultModal').style.display = 'none';

    // Mode badge
    document.getElementById('modeBadge').querySelector('.hud-value').textContent =
        game.mode === 'closed' ? 'Closed' : 'Open';

    // Timer
    timeRemaining = game.time_limit;
    updateTimerDisplay();
    clearInterval(timerInterval);
    timerInterval = setInterval(tickTimer, 1000);

    renderGrid();
    updateHUD();
}

function tickTimer() {
    timeRemaining--;
    updateTimerDisplay();

    if (timeRemaining <= 0) {
        clearInterval(timerInterval);
        showResult({
            valid: false,
            all_visited: false,
            path_cost: computeLocalPathCost(),
            score: { base: 0, efficiency_bonus: 0, time_bonus: 0, total: 0, is_optimal: false },
            message: '⏰ Time\'s up! You ran out of time.',
        });
    }
}

function updateTimerDisplay() {
    const el = document.getElementById('timerDisplay');
    el.textContent = timeRemaining;
    const hudItem = el.closest('.hud-item');
    if (timeRemaining <= 10) {
        hudItem.classList.add('timer-warning');
    } else {
        hudItem.classList.remove('timer-warning');
    }
    // Tick bounce
    el.classList.remove('timer-tick');
    void el.offsetWidth;
    el.classList.add('timer-tick');
    el.addEventListener('animationend', () => el.classList.remove('timer-tick'), { once: true });
}


// ══════════════════════════════════════════════════════════════════════
//  GRID RENDERING (DOM-based)
// ══════════════════════════════════════════════════════════════════════

function renderGrid() {
    const board = document.getElementById('gridBoard');
    board.innerHTML = '';
    board.style.gridTemplateColumns = `repeat(${game.grid_size}, 1fr)`;

    const totalCells = game.grid_size * game.grid_size;

    for (let row = 0; row < game.grid_size; row++) {
        for (let col = 0; col < game.grid_size; col++) {
            const cellType = game.grid[row][col];
            const cell = document.createElement('div');
            cell.className = 'grid-cell';
            cell.dataset.row = row;
            cell.dataset.col = col;

            // Stagger entrance animation — spread over 400 ms
            const idx = row * game.grid_size + col;
            cell.style.animationDelay = `${(idx / totalCells) * 400}ms`;

            switch (cellType) {
                case 'blocked':
                    cell.classList.add('cell-blocked');
                    break;
                case 'checkpoint':
                    cell.classList.add('cell-checkpoint', 'cell-checkpoint-pulse');
                    break;
                case 'origin':
                    cell.classList.add('cell-origin');
                    break;
                case 'destination':
                    cell.classList.add('cell-destination');
                    break;
                default:
                    cell.classList.add('cell-empty');
                    break;
            }

            // Store node id on the cell element
            const posKey = row + '-' + col;
            if (posToNodeId[posKey] !== undefined) {
                cell.dataset.nodeId = posToNodeId[posKey];
            }

            board.appendChild(cell);
        }
    }

    updatePathVisuals();
}

function updatePathVisuals() {
    if (!game) return;

    const board = document.getElementById('gridBoard');
    const cells = board.querySelectorAll('.grid-cell');
    const pathHead = path.length > 0 ? path[path.length - 1] : null;

    // Build a map of checkpoint labels
    const cpLabelByNodeId = {};
    game.checkpoints.forEach(cp => {
        cpLabelByNodeId[cp.node_id] = cp;
    });

    // Track which checkpoints are currently in the path (for ripple)
    const visitedInPath = new Set(path.filter(id => checkpointIds.has(id)));

    cells.forEach(cell => {
        const nodeId = parseInt(cell.dataset.nodeId);
        const row = parseInt(cell.dataset.row);
        const col = parseInt(cell.dataset.col);
        const cellType = game.grid[row][col];

        // Remove all path-related classes
        cell.classList.remove('in-path', 'path-trail', 'path-head', 'checkpoint-visited');
        // Remove step number badges, connectors, and labels
        cell.querySelectorAll('.step-number, .path-connector, .cell-label').forEach(el => el.remove());

        if (isNaN(nodeId)) return;

        // Determine path state for this cell
        let lastPathIndex = -1;
        for (let pi = path.length - 1; pi >= 0; pi--) {
            if (path[pi] === nodeId) {
                lastPathIndex = pi;
                break;
            }
        }
        const isInPath = lastPathIndex >= 0;
        const isHead = nodeId === pathHead;
        const isCheckpoint = checkpointIds.has(nodeId);

        if (isInPath) {
            if (isHead) {
                cell.classList.add('path-head');
            } else if (isCheckpoint) {
                cell.classList.add('checkpoint-visited');
            } else {
                cell.classList.add('path-trail');
            }

            // Inject collect-ripple for checkpoints (once per visit)
            if (isCheckpoint && !cell.querySelector('.collect-ripple')) {
                const ripple = document.createElement('span');
                ripple.className = 'collect-ripple';
                cell.appendChild(ripple);
                // Remove after animation completes so it can re-fire on undo+redo
                ripple.addEventListener('animationend', () => ripple.remove(), { once: true });
            }
        } else {
            // Remove stale ripple if undone
            cell.querySelectorAll('.collect-ripple').forEach(el => el.remove());
        }

        // Set label text
        let labelSpan = cell.querySelector('.cell-label');
        if (!labelSpan) {
            labelSpan = document.createElement('span');
            labelSpan.className = 'cell-label';
            cell.prepend(labelSpan);
        }
        if (cellType === 'origin') {
            labelSpan.textContent = 'S';
        } else if (cellType === 'destination') {
            labelSpan.textContent = 'E';
        } else if (cellType === 'checkpoint') {
            const cp = cpLabelByNodeId[nodeId];
            labelSpan.textContent = cp ? cp.label : '';
        } else {
            labelSpan.textContent = '';
        }

        // Add step number and connectors for path cells
        if (isInPath && lastPathIndex >= 0) {
            if (isCheckpoint) {
                const badge = document.createElement('span');
                badge.className = 'step-number';
                badge.textContent = lastPathIndex + 1;
                cell.appendChild(badge);
            }

            if (lastPathIndex < path.length - 1) {
                const nextId = path[lastPathIndex + 1];
                const nextPos = nodeIdToPos[nextId];
                if (nextPos) {
                    let direction = null;
                    if (nextPos.row === row && nextPos.col === col + 1) direction = 'right';
                    else if (nextPos.row === row && nextPos.col === col - 1) direction = 'left';
                    else if (nextPos.row === row + 1 && nextPos.col === col) direction = 'down';
                    else if (nextPos.row === row - 1 && nextPos.col === col) direction = 'up';

                    if (direction) {
                        const connector = document.createElement('span');
                        connector.className = `path-connector connector-${direction}`;
                        cell.appendChild(connector);
                    }
                }
            }
        }
    });
}


// ══════════════════════════════════════════════════════════════════════
//  INTERACTION
// ══════════════════════════════════════════════════════════════════════

function bindGameEvents() {
    const board = document.getElementById('gridBoard');

    board.addEventListener('click', (e) => {
        if (!game || game.status !== 'active') return;
        const cell = e.target.closest('.grid-cell');
        if (!cell) return;

        const nodeId = parseInt(cell.dataset.nodeId);
        if (isNaN(nodeId)) return;  // Blocked cell or no node

        addNodeToPath(nodeId, cell);
    });

    // Touch support
    board.addEventListener('touchstart', (e) => {
        if (!game || game.status !== 'active') return;
        e.preventDefault();
        const touch = e.touches[0];
        const cell = document.elementFromPoint(touch.clientX, touch.clientY);
        if (!cell || !cell.classList.contains('grid-cell')) return;

        const nodeId = parseInt(cell.dataset.nodeId);
        if (isNaN(nodeId)) return;

        addNodeToPath(nodeId, cell);
    }, { passive: false });

    document.getElementById('undoBtn').addEventListener('click', undoLast);
    document.getElementById('clearBtn').addEventListener('click', clearPath);
    document.getElementById('submitBtn').addEventListener('click', submitPath);
    document.getElementById('newGameBtn').addEventListener('click', () => {
        clearInterval(timerInterval);
        document.getElementById('replayBanner').style.display = 'none';
        document.getElementById('gridBoard').classList.remove('replay-active');
        document.getElementById('gameArea').style.display = 'none';
        document.getElementById('setupPanel').style.display = '';
    });
    document.getElementById('playAgainBtn').addEventListener('click', () => {
        document.getElementById('resultModal').style.display = 'none';
        document.getElementById('replayBanner').style.display = 'none';
        document.getElementById('gridBoard').classList.remove('replay-active');
        document.getElementById('gameArea').style.display = 'none';
        document.getElementById('setupPanel').style.display = '';
    });
    document.getElementById('showOptimalBtn').addEventListener('click', () => {
        document.getElementById('resultModal').style.display = 'none';
        replayOptimalPath();
    });
    document.getElementById('replayDoneBtn').addEventListener('click', () => {
        document.getElementById('replayBanner').style.display = 'none';
        document.getElementById('gridBoard').classList.remove('replay-active');
        clearReplayVisuals();
        updatePathVisuals();
    });
}

function addNodeToPath(nodeId, cellElement) {
    const lastId = path[path.length - 1];

    // Don't allow clicking the same node twice in a row
    if (nodeId === lastId) return;

    // Check if cell is blocked
    const node = nodeMap[nodeId];
    if (!node) return;

    // Check edge exists from last node (must be adjacent on grid)
    if (path.length > 0) {
        if (!adjacency[lastId] || !adjacency[lastId].has(nodeId)) {
            flashInvalid(cellElement);
            return;
        }
    }

    // In closed-loop mode, allow origin to be re-added only after visiting all checkpoints
    if (nodeId === game.origin && path.length > 1 && game.mode === 'closed') {
        path.push(nodeId);
        updatePathVisuals();
        updateHUD();
        return;
    }

    // Allow revisiting non-checkpoint cells (the player walks through the grid)
    // But don't allow revisiting checkpoint cells (they should be visited once)
    if (checkpointIds.has(nodeId) && path.includes(nodeId)) {
        return;
    }

    path.push(nodeId);
    updatePathVisuals();
    updateHUD();

    // Pop animation on the newly added cell
    if (cellElement) {
        cellElement.classList.remove('cell-pop');
        void cellElement.offsetWidth; // force reflow
        cellElement.classList.add('cell-pop');
        cellElement.addEventListener('animationend', () => cellElement.classList.remove('cell-pop'), { once: true });
    }
}

function undoLast() {
    if (path.length <= 1) return;
    const removedId = path[path.length - 1];
    path.pop();
    updatePathVisuals();
    updateHUD();

    // Shrink animation on the removed cell
    const pos = nodeIdToPos[removedId];
    if (pos) {
        const cell = document.querySelector(`.grid-cell[data-row="${pos.row}"][data-col="${pos.col}"]`);
        if (cell) {
            cell.classList.remove('cell-undo');
            void cell.offsetWidth;
            cell.classList.add('cell-undo');
            cell.addEventListener('animationend', () => cell.classList.remove('cell-undo'), { once: true });
        }
    }
}

function clearPath() {
    if (!game) return;
    path = [game.origin];
    updatePathVisuals();
    updateHUD();
}

function flashInvalid(cellElement) {
    const board = document.getElementById('gridBoard');
    board.classList.add('flash-error');
    if (cellElement) cellElement.classList.add('flash-invalid');
    setTimeout(() => {
        board.classList.remove('flash-error');
        if (cellElement) cellElement.classList.remove('flash-invalid');
    }, 300);
}


// ══════════════════════════════════════════════════════════════════════
//  HUD UPDATES
// ══════════════════════════════════════════════════════════════════════

function updateHUD() {
    const cost = computeLocalPathCost();
    document.getElementById('pathCostDisplay').textContent = cost.toFixed(1);

    // Count visited checkpoints
    const visitedCheckpoints = new Set(path.filter(id => checkpointIds.has(id)));
    document.getElementById('nodesVisited').textContent =
        `${visitedCheckpoints.size} / ${checkpointIds.size}`;
}

function computeLocalPathCost() {
    let total = 0;
    for (let i = 0; i < path.length - 1; i++) {
        const key = Math.min(path[i], path[i + 1]) + '-' + Math.max(path[i], path[i + 1]);
        const edge = edgeMap[key];
        if (edge) total += edge.weight;
    }
    return total;
}


// ══════════════════════════════════════════════════════════════════════
//  SUBMIT PATH
// ══════════════════════════════════════════════════════════════════════

async function submitPath() {
    if (!game) return;

    const submitBtn = document.getElementById('submitBtn');
    const board = document.getElementById('gridBoard');
    submitBtn.disabled = true;
    submitBtn.classList.add('loading');
    submitBtn.innerHTML = '<span class="btn-spinner"></span> Checking…';
    board.classList.add('validating');

    try {
        const resp = await fetch(`${API}/${game.game_id}/validate`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path }),
        });
        const result = await resp.json();
        clearInterval(timerInterval);
        board.classList.remove('validating');
        showResult(result);
    } catch (e) {
        alert('Failed to validate path.');
        board.classList.remove('validating');
    }

    submitBtn.innerHTML = '✓ Submit Path';
    submitBtn.classList.remove('loading');
    submitBtn.disabled = false;
}


// ══════════════════════════════════════════════════════════════════════
//  RESULT MODAL
// ══════════════════════════════════════════════════════════════════════

function showResult(result) {
    const modal = document.getElementById('resultModal');
    const icon = document.getElementById('resultIcon');
    const title = document.getElementById('resultTitle');
    const message = document.getElementById('resultMessage');
    const breakdown = document.getElementById('scoreBreakdown');
    const compare = document.getElementById('pathCompare');
    const effWrap = document.getElementById('efficiencyBarWrap');
    const effFill = document.getElementById('efficiencyBarFill');
    const effPct  = document.getElementById('efficiencyPct');
    const showOptBtn = document.getElementById('showOptimalBtn');

    // Reset optional elements
    effWrap.style.display = 'none';
    showOptBtn.style.display = 'none';

    if (result.all_visited && result.valid) {
        icon.textContent = result.score.is_optimal ? '🏆' : '✅';
        title.textContent = result.score.is_optimal ? 'Perfect Route!' : 'Path Complete!';
        title.style.color = result.score.is_optimal ? '#fbbf24' : '#22c55e';
        message.textContent = result.message;

        // Animate score numbers counting up
        animateCount('scoreBase', 0, result.score.base, 600);
        animateCount('scoreEfficiency', 0, result.score.efficiency_bonus, 800);
        animateCount('scoreTime', 0, result.score.time_bonus, 700);
        animateCount('scoreTotal', 0, result.score.total, 1000);
        breakdown.style.display = '';

        if (result.optimal_cost && result.optimal_cost > 0) {
            compare.style.display = '';
            document.getElementById('yourCost').textContent = result.path_cost.toFixed(1);
            document.getElementById('optimalCost').textContent = result.optimal_cost.toFixed(1);

            // Efficiency bar
            const pct = Math.min(100, Math.round((result.optimal_cost / result.path_cost) * 100));
            effWrap.style.display = '';
            effPct.textContent = pct + '%';
            // Animate bar fill after a short delay
            setTimeout(() => {
                effFill.style.width = pct + '%';
                effFill.style.background = pct >= 90
                    ? '#22c55e'
                    : pct >= 65
                    ? '#f97316'
                    : '#ef4444';
            }, 200);
        } else {
            compare.style.display = 'none';
        }

        // Store optimal path for replay and show button if not optimal
        if (!result.score.is_optimal && result.optimal_path && result.optimal_path.length > 0) {
            lastOptimalPath = result.optimal_path;
            showOptBtn.style.display = '';
        }

        if (result.score.is_optimal) {
            fireConfetti();
        }
    } else {
        icon.textContent = result.message.includes('Time') ? '⏰' : '❌';
        title.textContent = 'Not Quite!';
        title.style.color = '#f97316';
        message.textContent = result.message;
        breakdown.style.display = 'none';
        compare.style.display = 'none';
    }

    modal.style.display = '';
}

// Count-up animation helper
function animateCount(elId, from, to, duration) {
    const el = document.getElementById(elId);
    if (!el) return;
    const start = performance.now();
    function step(now) {
        const elapsed = now - start;
        const progress = Math.min(elapsed / duration, 1);
        // Ease-out cubic
        const eased = 1 - Math.pow(1 - progress, 3);
        el.textContent = Math.round(from + (to - from) * eased);
        if (progress < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
}


// ══════════════════════════════════════════════════════════════════════
//  OPTIMAL PATH REPLAY
// ══════════════════════════════════════════════════════════════════════

function clearReplayVisuals() {
    document.querySelectorAll('.grid-cell').forEach(cell => {
        cell.classList.remove('optimal-trail', 'optimal-head', 'optimal-checkpoint');
        cell.querySelectorAll('.path-connector.optimal-connector').forEach(el => el.remove());
    });
}

function getCellElement(nodeId) {
    const pos = nodeIdToPos[nodeId];
    if (!pos) return null;
    return document.querySelector(`.grid-cell[data-row="${pos.row}"][data-col="${pos.col}"]`);
}

function replayOptimalPath() {
    if (!lastOptimalPath || lastOptimalPath.length === 0) return;

    const board = document.getElementById('gridBoard');
    const banner = document.getElementById('replayBanner');
    const yourCostEl = document.getElementById('replayYourCost');
    const bestCostEl = document.getElementById('replayBestCost');
    const doneBtn = document.getElementById('replayDoneBtn');

    // Compute displayed costs
    let yourCost = 0;
    for (let i = 0; i < path.length - 1; i++) {
        const key = Math.min(path[i], path[i + 1]) + '-' + Math.max(path[i], path[i + 1]);
        const edge = edgeMap[key];
        if (edge) yourCost += edge.weight;
    }
    let optCost = 0;
    for (let i = 0; i < lastOptimalPath.length - 1; i++) {
        const key = Math.min(lastOptimalPath[i], lastOptimalPath[i + 1]) + '-' +
                    Math.max(lastOptimalPath[i], lastOptimalPath[i + 1]);
        const edge = edgeMap[key];
        if (edge) optCost += edge.weight;
    }
    yourCostEl.textContent = `Your route: ${yourCost.toFixed(1)}`;
    bestCostEl.textContent = `Optimal: ${optCost.toFixed(1)}`;

    // Show banner and activate board state
    banner.style.display = '';
    board.classList.add('replay-active');
    doneBtn.disabled = true;

    // Clear player path visuals and replay visuals
    clearReplayVisuals();

    let prevCell = null;
    const STEP_MS = 160;

    lastOptimalPath.forEach((nodeId, i) => {
        setTimeout(() => {
            // Demote previous head to trail
            if (prevCell) {
                prevCell.classList.remove('optimal-head');
                prevCell.classList.add('optimal-trail');
                if (checkpointIds.has(parseInt(prevCell.dataset.nodeId))) {
                    prevCell.classList.add('optimal-checkpoint');
                }
            }

            const cell = getCellElement(nodeId);
            if (cell) {
                cell.classList.add('optimal-head');

                // Draw connector from previous cell
                if (prevCell) {
                    const pRow = parseInt(prevCell.dataset.row);
                    const pCol = parseInt(prevCell.dataset.col);
                    const cRow = parseInt(cell.dataset.row);
                    const cCol = parseInt(cell.dataset.col);
                    let dir = null;
                    if (cRow === pRow && cCol === pCol + 1) dir = 'right';
                    else if (cRow === pRow && cCol === pCol - 1) dir = 'left';
                    else if (cRow === pRow + 1 && cCol === pCol) dir = 'down';
                    else if (cRow === pRow - 1 && cCol === pCol) dir = 'up';
                    if (dir) {
                        const conn = document.createElement('span');
                        conn.className = `path-connector connector-${dir} optimal-connector`;
                        prevCell.appendChild(conn);
                    }
                }

                // Ripple on checkpoints
                if (checkpointIds.has(nodeId) && !cell.querySelector('.collect-ripple')) {
                    const ripple = document.createElement('span');
                    ripple.className = 'collect-ripple';
                    cell.appendChild(ripple);
                    ripple.addEventListener('animationend', () => ripple.remove(), { once: true });
                }

                prevCell = cell;
            }

            // Done
            if (i === lastOptimalPath.length - 1) {
                doneBtn.disabled = false;
            }
        }, i * STEP_MS);
    });
}


// ══════════════════════════════════════════════════════════════════════
//  CONFETTI
// ══════════════════════════════════════════════════════════════════════

function fireConfetti() {
    const cvs = document.getElementById('confettiCanvas');
    const c = cvs.getContext('2d');
    cvs.width = window.innerWidth;
    cvs.height = window.innerHeight;

    const pieces = [];
    const colors = ['#1ba3a0', '#22c55e', '#f97316', '#ef4444', '#8b5cf6', '#fbbf24'];

    for (let i = 0; i < 160; i++) {
        pieces.push({
            x: Math.random() * cvs.width,
            y: Math.random() * -cvs.height,
            w: 6 + Math.random() * 6,
            h: 4 + Math.random() * 4,
            color: colors[Math.floor(Math.random() * colors.length)],
            vx: (Math.random() - 0.5) * 4,
            vy: 2 + Math.random() * 5,
            rot: Math.random() * Math.PI * 2,
            rotV: (Math.random() - 0.5) * 0.2,
            opacity: 1,
        });
    }

    let frame = 0;
    function animate() {
        frame++;
        c.clearRect(0, 0, cvs.width, cvs.height);

        pieces.forEach(p => {
            p.x += p.vx;
            p.y += p.vy;
            p.rot += p.rotV;
            p.vy += 0.05;

            if (frame > 90) p.opacity -= 0.015;

            c.save();
            c.translate(p.x, p.y);
            c.rotate(p.rot);
            c.globalAlpha = Math.max(0, p.opacity);
            c.fillStyle = p.color;
            c.fillRect(-p.w / 2, -p.h / 2, p.w, p.h);
            c.restore();
        });

        if (frame < 200 && pieces.some(p => p.opacity > 0)) {
            requestAnimationFrame(animate);
        } else {
            c.clearRect(0, 0, cvs.width, cvs.height);
        }
    }
    animate();
}