/* ═══════════════════════════════════════════════════════════════════
   Path Optimisation (TSP) — Game Engine
   Canvas renderer, interaction handler, and game state manager
   ═══════════════════════════════════════════════════════════════════ */

const API = '/api/game';

// ── State ────────────────────────────────────────────────────────────
let game = null;            // Server game state
let path = [];              // Player's current path (node ids)
let hoveredNode = null;     // Node under cursor
let timerInterval = null;
let timeRemaining = 0;
let canvas, ctx;
let canvasRect;
let dpr;                    // devicePixelRatio

// ── Derived maps (rebuilt each game) ─────────────────────────────────
let nodeMap = {};           // id → node
let edgeMap = {};           // "min-max" → edge
let adjacency = {};         // id → Set<id>

// ── Visual constants ─────────────────────────────────────────────────
const COLORS = {
    grid:           'rgba(100, 140, 255, 0.05)',
    gridDot:        'rgba(100, 140, 255, 0.12)',
    edge:           'rgba(100, 140, 255, 0.15)',
    edgeWeight:     'rgba(136, 146, 176, 0.7)',
    node:           '#1a2254',
    nodeBorder:     '#00d4ff',
    nodeLabel:      '#e8ecf8',
    origin:         '#00ffa3',
    destination:    '#ff6b35',
    pathLine:       '#00d4ff',
    pathLineGlow:   'rgba(0, 212, 255, 0.35)',
    visitedNode:    'rgba(0, 212, 255, 0.2)',
    hoverRing:      'rgba(0, 212, 255, 0.4)',
    invalidEdge:    '#ff3c5f',
};

const NODE_RADIUS = 22;
const PADDING = 50;

// ── Initialise ───────────────────────────────────────────────────────

document.addEventListener('DOMContentLoaded', () => {
    canvas = document.getElementById('gameCanvas');
    ctx = canvas.getContext('2d');
    dpr = window.devicePixelRatio || 1;

    initParticles();
    bindSetupEvents();
    bindGameEvents();
    window.addEventListener('resize', handleResize);
});


// ══════════════════════════════════════════════════════════════════════
//  BACKGROUND PARTICLES
// ══════════════════════════════════════════════════════════════════════

function initParticles() {
    const container = document.getElementById('bgParticles');
    for (let i = 0; i < 40; i++) {
        const p = document.createElement('div');
        p.className = 'particle';
        p.style.left = Math.random() * 100 + '%';
        p.style.animationDuration = (8 + Math.random() * 14) + 's';
        p.style.animationDelay = (Math.random() * 10) + 's';
        p.style.width = p.style.height = (2 + Math.random() * 3) + 'px';
        p.style.background = Math.random() > 0.5 ? '#00d4ff' : '#7b61ff';
        container.appendChild(p);
    }
}


// ══════════════════════════════════════════════════════════════════════
//  SETUP PANEL
// ══════════════════════════════════════════════════════════════════════

function bindSetupEvents() {
    // Toggle buttons in groups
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

    startBtn.innerHTML = '<span class="btn-glow"></span>Start Game';
    startBtn.disabled = false;

    // Build lookup maps
    nodeMap = {};
    edgeMap = {};
    adjacency = {};
    game.nodes.forEach(n => {
        nodeMap[n.id] = n;
        adjacency[n.id] = new Set();
    });
    game.edges.forEach(e => {
        const key = Math.min(e.source, e.target) + '-' + Math.max(e.source, e.target);
        edgeMap[key] = e;
        adjacency[e.source].add(e.target);
        adjacency[e.target].add(e.source);
    });

    // Initialise path with origin
    path = [game.origin];

    // UI transition
    document.getElementById('setupPanel').style.display = 'none';
    document.getElementById('gameArea').style.display = '';
    document.getElementById('resultModal').style.display = 'none';

    // Mode badge
    document.getElementById('modeBadge').querySelector('.hud-value').textContent =
        game.mode === 'closed' ? 'Closed Loop' : 'Open Path';

    // Timer
    timeRemaining = game.time_limit;
    updateTimerDisplay();
    clearInterval(timerInterval);
    timerInterval = setInterval(tickTimer, 1000);

    handleResize();
    render();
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
}


// ══════════════════════════════════════════════════════════════════════
//  CANVAS SIZING
// ══════════════════════════════════════════════════════════════════════

function handleResize() {
    if (!canvas) return;
    const wrapper = document.getElementById('canvasWrapper');
    const w = wrapper.clientWidth - 32;   // minus padding
    const h = wrapper.clientHeight - 32;
    const size = Math.min(w, h);
    canvas.style.width = size + 'px';
    canvas.style.height = size + 'px';
    canvas.width = size * dpr;
    canvas.height = size * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    canvasRect = canvas.getBoundingClientRect();
    render();
}


// ══════════════════════════════════════════════════════════════════════
//  COORDINATE MAPPING
// ══════════════════════════════════════════════════════════════════════

function gridToCanvas(gx, gy) {
    if (!game) return { x: 0, y: 0 };
    const size = canvas.width / dpr;
    const cellW = (size - PADDING * 2) / (game.grid_size - 1);
    const cellH = (size - PADDING * 2) / (game.grid_size - 1);
    return {
        x: PADDING + gx * cellW,
        y: PADDING + gy * cellH,
    };
}

function canvasToGrid(cx, cy) {
    if (!game) return null;
    const size = canvas.width / dpr;
    const cellW = (size - PADDING * 2) / (game.grid_size - 1);
    const cellH = (size - PADDING * 2) / (game.grid_size - 1);
    const gx = (cx - PADDING) / cellW;
    const gy = (cy - PADDING) / cellH;
    return { gx, gy };
}

function getNodeAtPos(cx, cy) {
    if (!game) return null;
    const hitRadius = NODE_RADIUS + 8;
    for (const n of game.nodes) {
        const pos = gridToCanvas(n.x, n.y);
        const dx = pos.x - cx;
        const dy = pos.y - cy;
        if (dx * dx + dy * dy <= hitRadius * hitRadius) return n;
    }
    return null;
}


// ══════════════════════════════════════════════════════════════════════
//  RENDERING
// ══════════════════════════════════════════════════════════════════════

function render() {
    if (!ctx || !game) return;
    const size = canvas.width / dpr;
    ctx.clearRect(0, 0, size, size);

    drawGrid(size);
    drawEdges();
    drawPath();
    drawNodes();
}

function drawGrid(size) {
    if (!game) return;
    const gs = game.grid_size;
    const cellW = (size - PADDING * 2) / (gs - 1);
    const cellH = (size - PADDING * 2) / (gs - 1);

    ctx.strokeStyle = COLORS.grid;
    ctx.lineWidth = 0.5;

    for (let i = 0; i < gs; i++) {
        // Vertical lines
        const x = PADDING + i * cellW;
        ctx.beginPath(); ctx.moveTo(x, PADDING); ctx.lineTo(x, PADDING + (gs - 1) * cellH); ctx.stroke();
        // Horizontal lines
        const y = PADDING + i * cellH;
        ctx.beginPath(); ctx.moveTo(PADDING, y); ctx.lineTo(PADDING + (gs - 1) * cellW, y); ctx.stroke();
    }

    // Grid dots
    ctx.fillStyle = COLORS.gridDot;
    for (let i = 0; i < gs; i++) {
        for (let j = 0; j < gs; j++) {
            const x = PADDING + i * cellW;
            const y = PADDING + j * cellH;
            ctx.beginPath();
            ctx.arc(x, y, 1.5, 0, Math.PI * 2);
            ctx.fill();
        }
    }
}

function drawEdges() {
    game.edges.forEach(e => {
        if (e.blocked) return;
        const a = gridToCanvas(nodeMap[e.source].x, nodeMap[e.source].y);
        const b = gridToCanvas(nodeMap[e.target].x, nodeMap[e.target].y);

        ctx.beginPath();
        ctx.moveTo(a.x, a.y);
        ctx.lineTo(b.x, b.y);
        ctx.strokeStyle = COLORS.edge;
        ctx.lineWidth = 1.5;
        ctx.stroke();

        // Weight label (only if game has weighted edges, i.e. not all equal)
        if (game.difficulty !== 'easy') {
            const mx = (a.x + b.x) / 2;
            const my = (a.y + b.y) / 2;
            ctx.font = '500 10px Inter';
            ctx.fillStyle = COLORS.edgeWeight;
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';

            // Background pill for readability
            const text = String(e.weight);
            const tw = ctx.measureText(text).width + 8;
            ctx.fillStyle = 'rgba(6,10,26,0.75)';
            ctx.beginPath();
            ctx.roundRect(mx - tw / 2, my - 8, tw, 16, 4);
            ctx.fill();

            ctx.fillStyle = COLORS.edgeWeight;
            ctx.fillText(text, mx, my);
        }
    });
}

function drawPath() {
    if (path.length < 2) return;

    // Glow layer
    ctx.beginPath();
    for (let i = 0; i < path.length; i++) {
        const n = nodeMap[path[i]];
        const pos = gridToCanvas(n.x, n.y);
        if (i === 0) ctx.moveTo(pos.x, pos.y);
        else ctx.lineTo(pos.x, pos.y);
    }
    ctx.strokeStyle = COLORS.pathLineGlow;
    ctx.lineWidth = 10;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.stroke();

    // Main line
    ctx.beginPath();
    for (let i = 0; i < path.length; i++) {
        const n = nodeMap[path[i]];
        const pos = gridToCanvas(n.x, n.y);
        if (i === 0) ctx.moveTo(pos.x, pos.y);
        else ctx.lineTo(pos.x, pos.y);
    }
    ctx.strokeStyle = COLORS.pathLine;
    ctx.lineWidth = 3;
    ctx.stroke();

    // Direction arrows along the path
    for (let i = 0; i < path.length - 1; i++) {
        const a = gridToCanvas(nodeMap[path[i]].x, nodeMap[path[i]].y);
        const b = gridToCanvas(nodeMap[path[i + 1]].x, nodeMap[path[i + 1]].y);
        const mx = (a.x + b.x) / 2;
        const my = (a.y + b.y) / 2;
        const angle = Math.atan2(b.y - a.y, b.x - a.x);
        const arrowSize = 6;

        ctx.save();
        ctx.translate(mx, my);
        ctx.rotate(angle);
        ctx.beginPath();
        ctx.moveTo(arrowSize, 0);
        ctx.lineTo(-arrowSize, -arrowSize);
        ctx.lineTo(-arrowSize, arrowSize);
        ctx.closePath();
        ctx.fillStyle = COLORS.pathLine;
        ctx.fill();
        ctx.restore();
    }
}

function drawNodes() {
    const pathSet = new Set(path);

    game.nodes.forEach(n => {
        const pos = gridToCanvas(n.x, n.y);
        const isInPath = pathSet.has(n.id);
        const isOrigin = n.is_origin;
        const isDest = n.is_destination;
        const isHovered = hoveredNode && hoveredNode.id === n.id;
        const isLast = path.length > 0 && path[path.length - 1] === n.id;

        // Outer glow for origin/destination
        if (isOrigin || isDest) {
            ctx.beginPath();
            ctx.arc(pos.x, pos.y, NODE_RADIUS + 8, 0, Math.PI * 2);
            ctx.fillStyle = isOrigin
                ? 'rgba(0, 255, 163, 0.08)'
                : 'rgba(255, 107, 53, 0.08)';
            ctx.fill();
        }

        // Hover ring
        if (isHovered) {
            ctx.beginPath();
            ctx.arc(pos.x, pos.y, NODE_RADIUS + 6, 0, Math.PI * 2);
            ctx.strokeStyle = COLORS.hoverRing;
            ctx.lineWidth = 2;
            ctx.stroke();
        }

        // Node circle
        ctx.beginPath();
        ctx.arc(pos.x, pos.y, NODE_RADIUS, 0, Math.PI * 2);
        ctx.fillStyle = isInPath ? 'rgba(0, 212, 255, 0.15)' : COLORS.node;
        ctx.fill();

        // Border
        let borderColor = COLORS.nodeBorder;
        if (isOrigin) borderColor = COLORS.origin;
        if (isDest) borderColor = COLORS.destination;
        if (isLast) borderColor = '#ffffff';

        ctx.strokeStyle = borderColor;
        ctx.lineWidth = isInPath ? 2.5 : 1.5;
        ctx.stroke();

        // Label
        ctx.font = '600 14px Outfit';
        ctx.fillStyle = COLORS.nodeLabel;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(n.label, pos.x, pos.y);

        // Origin / Destination badge
        if (isOrigin || isDest) {
            const badge = isOrigin ? 'START' : 'END';
            ctx.font = '600 8px Inter';
            ctx.fillStyle = isOrigin ? COLORS.origin : COLORS.destination;
            ctx.fillText(badge, pos.x, pos.y + NODE_RADIUS + 12);
        }
    });
}


// ══════════════════════════════════════════════════════════════════════
//  INTERACTION
// ══════════════════════════════════════════════════════════════════════

function bindGameEvents() {
    canvas.addEventListener('mousemove', (e) => {
        if (!game) return;
        const rect = canvas.getBoundingClientRect();
        const cx = e.clientX - rect.left;
        const cy = e.clientY - rect.top;
        const prev = hoveredNode;
        hoveredNode = getNodeAtPos(cx, cy);
        if (prev !== hoveredNode) render();
        canvas.style.cursor = hoveredNode ? 'pointer' : 'default';
    });

    canvas.addEventListener('click', (e) => {
        if (!game || game.status !== 'active') return;
        const rect = canvas.getBoundingClientRect();
        const cx = e.clientX - rect.left;
        const cy = e.clientY - rect.top;
        const node = getNodeAtPos(cx, cy);
        if (!node) return;

        addNodeToPath(node.id);
    });

    // Touch support
    canvas.addEventListener('touchstart', (e) => {
        if (!game || game.status !== 'active') return;
        e.preventDefault();
        const touch = e.touches[0];
        const rect = canvas.getBoundingClientRect();
        const cx = touch.clientX - rect.left;
        const cy = touch.clientY - rect.top;
        const node = getNodeAtPos(cx, cy);
        if (!node) return;
        addNodeToPath(node.id);
    }, { passive: false });

    document.getElementById('undoBtn').addEventListener('click', undoLast);
    document.getElementById('clearBtn').addEventListener('click', clearPath);
    document.getElementById('submitBtn').addEventListener('click', submitPath);
    document.getElementById('newGameBtn').addEventListener('click', () => {
        clearInterval(timerInterval);
        document.getElementById('gameArea').style.display = 'none';
        document.getElementById('setupPanel').style.display = '';
    });
    document.getElementById('playAgainBtn').addEventListener('click', () => {
        document.getElementById('resultModal').style.display = 'none';
        document.getElementById('gameArea').style.display = 'none';
        document.getElementById('setupPanel').style.display = '';
    });
}

function addNodeToPath(nodeId) {
    const lastId = path[path.length - 1];

    // Don't allow clicking the same node twice in a row
    if (nodeId === lastId) return;

    // Check edge exists from last node
    if (path.length > 0) {
        if (!adjacency[lastId] || !adjacency[lastId].has(nodeId)) {
            // Flash invalid
            flashInvalidEdge(lastId, nodeId);
            return;
        }
    }

    // In closed-loop mode, allow origin to be re-added only as the final step
    if (nodeId === game.origin && path.length > 1 && game.mode === 'closed') {
        path.push(nodeId);
        render();
        updateHUD();
        return;
    }

    // Don't visit a non-origin node twice
    if (path.includes(nodeId) && nodeId !== game.origin) {
        return;
    }

    path.push(nodeId);
    render();
    updateHUD();
}

function undoLast() {
    if (path.length <= 1) return;   // Keep origin
    path.pop();
    render();
    updateHUD();
}

function clearPath() {
    if (!game) return;
    path = [game.origin];
    render();
    updateHUD();
}

function flashInvalidEdge(from, to) {
    // Visual feedback: briefly flash canvas border red
    const wrapper = document.getElementById('canvasWrapper');
    wrapper.style.borderColor = COLORS.invalidEdge;
    wrapper.style.boxShadow = `0 0 20px ${COLORS.invalidEdge}40`;
    setTimeout(() => {
        wrapper.style.borderColor = '';
        wrapper.style.boxShadow = '';
    }, 300);
}


// ══════════════════════════════════════════════════════════════════════
//  HUD UPDATES
// ══════════════════════════════════════════════════════════════════════

function updateHUD() {
    const cost = computeLocalPathCost();
    document.getElementById('pathCostDisplay').textContent = cost.toFixed(1);

    const uniqueVisited = new Set(path);
    document.getElementById('nodesVisited').textContent =
        `${uniqueVisited.size} / ${game.nodes.length}`;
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
    submitBtn.disabled = true;
    submitBtn.textContent = 'Checking…';

    try {
        const resp = await fetch(`${API}/${game.game_id}/validate`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path }),
        });
        const result = await resp.json();
        clearInterval(timerInterval);
        showResult(result);
    } catch (e) {
        alert('Failed to validate path.');
    }

    submitBtn.innerHTML = '<span class="btn-glow"></span>✓ Submit Path';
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

    if (result.all_visited && result.valid) {
        // Win
        icon.textContent = result.score.is_optimal ? '🏆' : '✅';
        title.textContent = result.score.is_optimal ? 'Perfect Route!' : 'Path Complete!';
        title.style.color = result.score.is_optimal ? '#ffd700' : '#00ffa3';
        message.textContent = result.message;

        document.getElementById('scoreBase').textContent = result.score.base;
        document.getElementById('scoreEfficiency').textContent = result.score.efficiency_bonus;
        document.getElementById('scoreTime').textContent = result.score.time_bonus;
        document.getElementById('scoreTotal').textContent = result.score.total;
        breakdown.style.display = '';

        // Path comparison (only show if we got the actual score)
        if (result.score.total > 0) {
            compare.style.display = '';
            document.getElementById('yourCost').textContent = result.path_cost.toFixed(1);
            // Calculate optimal from efficiency: optimal = player_cost * efficiency / 1000
            const optimalApprox = result.path_cost * result.score.efficiency_bonus / 1000;
            document.getElementById('optimalCost').textContent = optimalApprox.toFixed(1);
        } else {
            compare.style.display = 'none';
        }

        // Confetti for optimal or win
        if (result.score.is_optimal) {
            fireConfetti();
        }
    } else {
        // Loss or invalid path
        icon.textContent = result.message.includes('Time') ? '⏰' : '❌';
        title.textContent = 'Not Quite!';
        title.style.color = '#ff6b35';
        message.textContent = result.message;
        breakdown.style.display = 'none';
        compare.style.display = 'none';
    }

    modal.style.display = '';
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
    const colors = ['#00d4ff', '#00ffa3', '#ff6b35', '#ff3cac', '#7b61ff', '#ffd700'];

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
