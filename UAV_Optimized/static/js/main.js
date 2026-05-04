// 全局游戏数据
const TOTAL_POWER = (typeof fixedParams !== 'undefined' && fixedParams.Q) ? fixedParams.Q : 360000;
const TOTAL_TIME = (typeof fixedParams !== 'undefined' && fixedParams.t_max) ? fixedParams.t_max : 3600;
const TOTAL_TASKS = Array.isArray(tasks) ? tasks.length : 6;

let selectedTask = null;
let selectedWire = null;
let selectedNoFlyZoneIndices = null;
let highlightDepot = false;
let totalScore = 0;
let remainingPower = TOTAL_POWER;
let remainingTime = TOTAL_TIME;
let doneTasks = 0;
let doneTaskIds = [];
let lastPos = [0, 0]; // 初始位置：基地 (0,0)
let scoreChart = null;
let gameOver = false;
let currentWindSpeed = 8;
let flightPaths = [];
let noFlyZones = []; // 禁飞区数据

// 历史栈（撤销功能）
let historyStack = [];

// 保存当前状态到历史（深拷贝）
function pushState() {
    const state = {
        totalScore: totalScore,
        remainingPower: remainingPower,
        remainingTime: remainingTime,
        doneTasks: doneTasks,
        doneTaskIds: [...doneTaskIds],
        lastPos: [...lastPos],
        flightPaths: JSON.parse(JSON.stringify(flightPaths)),
        gameOver: gameOver
    };
    historyStack.push(state);
    if (historyStack.length > 20) historyStack.shift();
}

// 撤销
function undo() {
    if (historyStack.length === 0) {
        showStatus('没有可撤销的操作了', 'warning');
        return;
    }
    const prev = historyStack.pop();
    totalScore = prev.totalScore;
    remainingPower = prev.remainingPower;
    remainingTime = prev.remainingTime;
    doneTasks = prev.doneTasks;
    doneTaskIds = [...prev.doneTaskIds];
    lastPos = [...prev.lastPos];
    flightPaths = JSON.parse(JSON.stringify(prev.flightPaths));
    gameOver = prev.gameOver;
    
    updateUI();
    drawMap();
    showStatus('已撤销上一步操作', 'success');
}

// 清除当前操作（保留任务点）
function clearOperations() {
    historyStack = [];
    totalScore = 0;
    remainingPower = TOTAL_POWER;
    remainingTime = TOTAL_TIME;
    doneTasks = 0;
    doneTaskIds = [];
    lastPos = [0, 0];
    flightPaths = [];
    gameOver = false;
    
    updateUI();
    drawMap();
    showStatus('已清除操作记录，任务点保持不变', 'success');
}

// 重新生成场景
async function regenerateScene() {
    try {
        const response = await fetch('/new-scene');
        const data = await response.json();
        
        // 更新全局数据
        tasks.length = 0;
        data.tasks.forEach(t => tasks.push(t));
        
        powerEdges.length = 0;
        data.power_lines.forEach(line => {
            const startIdx = tasks.findIndex(t => t.pos[0] === line.start[0] && t.pos[1] === line.start[1]);
            const endIdx = tasks.findIndex(t => t.pos[0] === line.end[0] && t.pos[1] === line.end[1]);
            if (startIdx >= 0 && endIdx >= 0) {
                powerEdges.push([startIdx, endIdx, line.sag]);
            }
        });
        
        blockedArc = data.blocked_arc;
        noFlyPolygon = data.no_fly_polygon;
        
        // 重置游戏状态
        historyStack = [];
        totalScore = 0;
        remainingPower = TOTAL_POWER;
        remainingTime = TOTAL_TIME;
        doneTasks = 0;
        doneTaskIds = [];
        lastPos = [0, 0];
        flightPaths = [];
        gameOver = false;
        selectedTask = null;
        selectedWire = null;
        selectedNoFlyZoneIndices = null;
        highlightDepot = false;
        tasks.forEach(t => t.highlight = false);
        
        updateUI();
        initNoFlyZones();
        drawMap();
        showStatus('已重新生成任务点', 'success');
    } catch (error) {
        console.error('Failed to regenerate scene:', error);
        showStatus('重新生成失败', 'danger');
    }
}

// 更新UI显示
function updateUI() {
    document.getElementById('total-score').innerText = totalScore.toFixed(2);
    const powerPercent = (remainingPower / TOTAL_POWER * 100).toFixed(1);
    document.getElementById('power').innerText = powerPercent + '%';
    const timePercent = (remainingTime / TOTAL_TIME * 100).toFixed(1);
    document.getElementById('time').innerText = timePercent + '%';
    document.getElementById('done').innerText = `${doneTasks}/${TOTAL_TASKS}`;
    
    if (remainingPower < TOTAL_POWER * 0.2) {
        document.getElementById('power-pill').classList.add('danger');
    } else {
        document.getElementById('power-pill').classList.remove('danger');
    }
    
    if (remainingTime < TOTAL_TIME * 0.2) {
        document.getElementById('time-pill').classList.add('warning');
    } else {
        document.getElementById('time-pill').classList.remove('warning');
    }
    
    document.getElementById('exec-btn').disabled = true;
    document.getElementById('task-info').innerHTML = '请在地图上点击电塔或导线查看信息';
    
    document.getElementById('score-card').style.display = 'none';
}

// Canvas 相关
let canvas, ctx;
let mapPadding = 40;

// 初始化
function init() {
    canvas = document.getElementById('map-canvas');
    const mapSection = document.querySelector('.map-section');
    canvas.width = mapSection.clientWidth;
    canvas.height = mapSection.clientHeight;
    ctx = canvas.getContext('2d');
    
    // 初始化禁飞区
    initNoFlyZones();
    
    // 绑定事件
    canvas.addEventListener('click', handleCanvasClick);
    window.addEventListener('resize', () => {
        canvas.width = mapSection.clientWidth;
        canvas.height = mapSection.clientHeight;
        drawMap();
    });
    
    // 绑定控制按钮事件
    document.getElementById('undoBtn').onclick = undo;
    document.getElementById('clearBtn').onclick = clearOperations;
    document.getElementById('regenerateBtn').onclick = regenerateScene;
    
    // 初始化悬浮提示（速度档和高度档）
    initTooltips();
    
    // 绘制初始地图
    drawMap();
}

// 初始化悬浮提示（速度档和高度档）
function initTooltips() {
    const speedButtons = document.querySelectorAll('[data-speed]');
    const heightButtons = document.querySelectorAll('[data-height]');
    
    const addTooltip = (btn) => {
        btn.addEventListener('mouseenter', (e) => {
            const powerFactor = parseFloat(btn.dataset.powerFactor);
            if (powerFactor > 1.0) {
                const increasePercent = ((powerFactor - 1.0) * 100).toFixed(0);
                showTooltip(e, `+${increasePercent}% 功耗`);
            } else if (powerFactor === 1.0) {
                showTooltip(e, '无额外功耗');
            }
        });
        
        btn.addEventListener('mouseleave', hideTooltip);
    };
    
    speedButtons.forEach(addTooltip);
    heightButtons.forEach(addTooltip);
}

let tooltipElement = null;
function showTooltip(e, text) {
    hideTooltip();
    tooltipElement = document.createElement('div');
    tooltipElement.className = 'hover-tooltip';
    tooltipElement.innerText = text;
    tooltipElement.style.position = 'fixed';
    tooltipElement.style.backgroundColor = '#ff9800';
    tooltipElement.style.color = '#fff';
    tooltipElement.style.padding = '4px 8px';
    tooltipElement.style.borderRadius = '4px';
    tooltipElement.style.fontSize = '0.75rem';
    tooltipElement.style.pointerEvents = 'none';
    tooltipElement.style.zIndex = '1000';
    document.body.appendChild(tooltipElement);
    
    const rect = e.target.getBoundingClientRect();
    tooltipElement.style.left = rect.left + 'px';
    tooltipElement.style.top = (rect.top - tooltipElement.offsetHeight - 8) + 'px';
}

function hideTooltip() {
    if (tooltipElement) {
        tooltipElement.remove();
        tooltipElement = null;
    }
}

// 生成禁飞区多边形（以中点为圆心的小正多边形，不覆盖导线）
function createNoFlyZonePolygon(p1, p2, vertexCount = 6) {
    const cx = (p1[0] + p2[0]) / 2;
    const cy = (p1[1] + p2[1]) / 2;
    const dx = p2[0] - p1[0];
    const dy = p2[1] - p1[1];
    const length = Math.hypot(dx, dy);
    if (length < 0.001) return [];
    
    const angle = Math.atan2(dy, dx);
    // 长轴长度（沿连线方向）：连线长度的 0.4~0.6 倍
    const longAxis = length * (0.4 + Math.random() * 0.2);
    // 短轴长度（垂直方向）：长轴的 0.4~0.6 倍
    const shortAxis = longAxis * (0.4 + Math.random() * 0.2);
    
    const vertices = [];
    for (let i = 0; i < vertexCount; i++) {
        const t = (i / vertexCount) * 2 * Math.PI;
        // 椭圆形参数方程（长轴在 x 方向，短轴在 y 方向）
        const x_ell = longAxis * Math.cos(t);
        const y_ell = shortAxis * Math.sin(t);
        // 添加随机扰动（最大偏移为短轴的 0.3 倍）
        const jitter = shortAxis * 0.3;
        const x_jitter = (Math.random() - 0.5) * jitter;
        const y_jitter = (Math.random() - 0.5) * jitter;
        // 旋转并对齐到连线方向
        const x_rot = x_ell * Math.cos(angle) - y_ell * Math.sin(angle);
        const y_rot = x_ell * Math.sin(angle) + y_ell * Math.cos(angle);
        const x = cx + x_rot + x_jitter;
        const y = cy + y_rot + y_jitter;
        vertices.push([x, y]);
    }
    return vertices;
}

// 检测线段是否与多边形相交
function isSegmentIntersectPolygon(segStart, segEnd, polygon) {
    // 检查线段是否与多边形任意边相交
    for (let i = 0; i < polygon.length; i++) {
        const p1 = polygon[i];
        const p2 = polygon[(i+1) % polygon.length];
        if (segmentsIntersect(segStart, segEnd, p1, p2)) return true;
    }
    // 检查线段端点是否在多边形内
    if (pointInPolygon(segStart[0], segStart[1], polygon)) return true;
    if (pointInPolygon(segEnd[0], segEnd[1], polygon)) return true;
    // 检查多边形顶点是否在线段上
    for (let p of polygon) {
        if (pointOnSegment(p, segStart, segEnd)) return true;
    }
    return false;
}

function pointOnSegment(p, a, b) {
    const orient = (q,r) => (r[0]-q[0])*(p[1]-q[1]) - (p[0]-q[0])*(r[1]-q[1]);
    if (Math.abs(orient(a,b)) > 0.0001) return false;
    const minX = Math.min(a[0], b[0]), maxX = Math.max(a[0], b[0]);
    const minY = Math.min(a[1], b[1]), maxY = Math.max(a[1], b[1]);
    return p[0] >= minX - 0.0001 && p[0] <= maxX + 0.0001 &&
           p[1] >= minY - 0.0001 && p[1] <= maxY + 0.0001;
}

function segmentsIntersect(a, b, c, d) {
    const orient = (p,q,r) => (q[0]-p[0])*(r[1]-p[1]) - (r[0]-p[0])*(q[1]-p[1]);
    const o1 = orient(a,b,c);
    const o2 = orient(a,b,d);
    const o3 = orient(c,d,a);
    const o4 = orient(c,d,b);
    return (o1*o2 < 0) && (o3*o4 < 0);
}

// 初始化禁飞区
function initNoFlyZones() {
    noFlyZones = [];
    if (!blockedArc || !noFlyPolygon) return;
    const i = blockedArc[0];
    const j = blockedArc[1];
    
    // 多边形顶点已由后端计算好（世界坐标）
    noFlyZones.push({
        indices: [i, j],
        polygon: noFlyPolygon
    });
}

// 射线法检测点是否在多边形内
function pointInPolygon(px, py, vertices) {
    let inside = false;
    for (let i = 0, j = vertices.length - 1; i < vertices.length; j = i++) {
        const xi = vertices[i][0], yi = vertices[i][1];
        const xj = vertices[j][0], yj = vertices[j][1];
        const intersect = ((yi > py) !== (yj > py)) &&
            (px < (xj - xi) * (py - yi) / (yj - yi) + xi);
        if (intersect) inside = !inside;
    }
    return inside;
}

// 高亮电塔（通过全局任务数组，重绘时改变颜色）
function highlightTowers(indices) {
    // 重置所有电塔高亮状态
    tasks.forEach((t, idx) => { t.highlight = false; });
    indices.forEach(idx => { if (tasks[idx]) tasks[idx].highlight = true; });
    drawMap();
    setTimeout(() => {
        indices.forEach(idx => { if (tasks[idx]) tasks[idx].highlight = false; });
        drawMap();
    }, 3000);
}

// 显示临时消息
function showTemporaryMessage(msg) {
    const infoDiv = document.getElementById('task-info');
    const original = infoDiv.innerHTML;
    infoDiv.innerHTML = `<div style="color:#ff6666; background:#330000; padding:8px; margin-bottom:8px; border-radius:4px; font-weight:bold;">⚠️ ${msg}</div>` + original;
    setTimeout(() => { infoDiv.innerHTML = original; }, 5000);
}

// 获取坐标边界
function getCoordBounds() {
    let maxAbsX = 1;
    let maxAbsY = 1;
    tasks.forEach(task => {
        maxAbsX = Math.max(maxAbsX, Math.abs(task.pos[0]));
        maxAbsY = Math.max(maxAbsY, Math.abs(task.pos[1]));
    });
    return { maxAbsX, maxAbsY };
}

// 坐标映射函数
function mapCoords(pos) {
    const centerX = canvas.width / 2;
    const centerY = canvas.height / 2;
    const { maxAbsX, maxAbsY } = getCoordBounds();
    const usableHalfW = Math.max(1, centerX - mapPadding);
    const usableHalfH = Math.max(1, centerY - mapPadding);
    const scale = Math.min(usableHalfW / maxAbsX, usableHalfH / maxAbsY);
    
    const x = centerX + pos[0] * scale;
    const y = centerY - pos[1] * scale;
    return { x, y };
}

// 反向坐标映射（从 Canvas 坐标到逻辑坐标）
function reverseMapCoords(canvasX, canvasY) {
    const centerX = canvas.width / 2;
    const centerY = canvas.height / 2;
    const { maxAbsX, maxAbsY } = getCoordBounds();
    const usableHalfW = Math.max(1, centerX - mapPadding);
    const usableHalfH = Math.max(1, centerY - mapPadding);
    const scale = Math.min(usableHalfW / maxAbsX, usableHalfH / maxAbsY);
    
    const x = (canvasX - centerX) / scale;
    const y = (centerY - canvasY) / scale;
    return { x, y };
}

// 计算点到线段的距离
function pointToSegmentDistance(px, py, x1, y1, x2, y2) {
    const lineLenSq = (x2 - x1) ** 2 + (y2 - y1) ** 2;
    if (lineLenSq === 0) return Math.sqrt((px - x1) ** 2 + (py - y1) ** 2);
    
    let t = ((px - x1) * (x2 - x1) + (py - y1) * (y2 - y1)) / lineLenSq;
    t = Math.max(0, Math.min(1, t));
    
    const projX = x1 + t * (x2 - x1);
    const projY = y1 + t * (y2 - y1);
    
    return Math.sqrt((px - projX) ** 2 + (py - projY) ** 2);
}

// 绘制地图
function drawMap() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    
    // 绘制网格背景
    ctx.strokeStyle = 'rgba(255, 255, 255, 0.05)';
    ctx.lineWidth = 1;
    for (let i = 0; i < canvas.width; i += 50) {
        ctx.beginPath();
        ctx.moveTo(i, 0);
        ctx.lineTo(i, canvas.height);
        ctx.stroke();
    }
    for (let i = 0; i < canvas.height; i += 50) {
        ctx.beginPath();
        ctx.moveTo(0, i);
        ctx.lineTo(canvas.width, i);
        ctx.stroke();
    }
    
    // 绘制禁飞区（在高压线下面）
    drawNoFlyZones();
    
    // 绘制高压线
    drawPowerLines();
    
    // 绘制已飞路径
    drawFlightPaths();
    
    // 绘制基地
    drawBase();
    
    // 绘制电塔
    drawTowers();
}

// 绘制禁飞区
function drawNoFlyZones() {
    if (!noFlyZones.length) return;
    noFlyZones.forEach(zone => {
        const screenPoints = zone.polygon.map(p => mapCoords(p));
        const isSelected = selectedNoFlyZoneIndices && 
                           selectedNoFlyZoneIndices[0] === zone.indices[0] && 
                           selectedNoFlyZoneIndices[1] === zone.indices[1];
        
        ctx.beginPath();
        ctx.moveTo(screenPoints[0].x, screenPoints[0].y);
        for (let i = 1; i < screenPoints.length; i++) {
            ctx.lineTo(screenPoints[i].x, screenPoints[i].y);
        }
        ctx.closePath();
        ctx.fillStyle = isSelected ? 'rgba(244, 67, 54, 0.35)' : 'rgba(244, 67, 54, 0.2)';
        ctx.fill();
        ctx.strokeStyle = isSelected ? '#f44336' : 'rgba(244, 67, 54, 0.7)';
        ctx.lineWidth = isSelected ? 3 : 2;
        ctx.stroke();
        
        // 选中时加粗边框
        if (isSelected) {
            ctx.strokeStyle = '#d32f2f';
            ctx.lineWidth = 2;
            ctx.stroke();
        }
    });
}

// 绘制高压线
function drawPowerLines() {
    if (!Array.isArray(powerEdges)) return;
    
    powerEdges.forEach(edge => {
        const startTask = tasks[edge[0]];
        const endTask = tasks[edge[1]];
        const sagHeight = edge[2];
        
        if (!startTask || !endTask) return;
        
        const start = mapCoords(startTask.pos);
        const end = mapCoords(endTask.pos);
        
        ctx.strokeStyle = selectedWire && selectedWire === edge ? '#ff9800' : '#ffeb3b';
        ctx.lineWidth = selectedWire && selectedWire === edge ? 4 : 2;
        ctx.beginPath();
        ctx.moveTo(start.x, start.y);
        ctx.lineTo(end.x, end.y);
        ctx.stroke();
        
        // 绘制弧垂点
        const midX = (start.x + end.x) / 2;
        const midY = (start.y + end.y) / 2;
        ctx.fillStyle = 'rgba(255, 235, 59, 0.5)';
        ctx.beginPath();
        ctx.arc(midX, midY, 6, 0, Math.PI * 2);
        ctx.fill();
    });
}

// 绘制阻断区
function drawBlockedArea() {
    if (!blockedArc || !Array.isArray(blockedArc)) return;
    
    const b1 = blockedArc[0];
    const b2 = blockedArc[1];
    
    let startPos, endPos;
    
    // 判断起点和终点是否是基地
    if (b1 === -1) {
        startPos = [0, 0];
        endPos = tasks[b2] ? tasks[b2].pos : null;
    } else if (b2 === -1) {
        startPos = tasks[b1] ? tasks[b1].pos : null;
        endPos = [0, 0];
    } else {
        startPos = tasks[b1] ? tasks[b1].pos : null;
        endPos = tasks[b2] ? tasks[b2].pos : null;
    }
    
    if (!startPos || !endPos) return;
    
    const start = mapCoords(startPos);
    const end = mapCoords(endPos);
    
    ctx.strokeStyle = '#f44336';
    ctx.lineWidth = 3;
    ctx.setLineDash([10, 5]);
    ctx.beginPath();
    ctx.moveTo(start.x, start.y);
    ctx.lineTo(end.x, end.y);
    ctx.stroke();
    ctx.setLineDash([]);
}

// 绘制基地
function drawBase() {
    const base = mapCoords([0, 0]);
    ctx.fillStyle = highlightDepot ? '#f44336' : '#4caf50';
    ctx.beginPath();
    ctx.arc(base.x, base.y, 15, 0, Math.PI * 2);
    ctx.fill();
    
    ctx.fillStyle = '#ffffff';
    ctx.font = 'bold 12px Arial';
    ctx.textAlign = 'center';
    ctx.fillText('基地', base.x, base.y + 30);
}

// 绘制电塔
function drawTowers() {
    tasks.forEach((task, index) => {
        const pos = mapCoords(task.pos);
        const isSelected = selectedTask && selectedTask.id === task.id;
        const isDone = doneTaskIds.includes(task.id);
        const isHighlighted = task.highlight;
        const isNoFlyZone = selectedNoFlyZoneIndices && 
                           (selectedNoFlyZoneIndices[0] === index || selectedNoFlyZoneIndices[1] === index);
        
        if (isHighlighted) {
            ctx.shadowBlur = 15;
            ctx.shadowColor = '#f44336';
            ctx.fillStyle = '#f44336';
        } else if (isNoFlyZone) {
            ctx.shadowBlur = 15;
            ctx.shadowColor = '#f44336';
            ctx.fillStyle = '#f44336';
        } else {
            ctx.shadowBlur = 0;
            ctx.fillStyle = isDone ? '#9e9e9e' : (isSelected ? '#2196f3' : '#00bcd4');
        }
        ctx.beginPath();
        ctx.arc(pos.x, pos.y, isSelected ? 18 : 14, 0, Math.PI * 2);
        ctx.fill();
        ctx.shadowBlur = 0;
        
        ctx.strokeStyle = isSelected ? '#fff' : 'rgba(255,255,255,0.3)';
        ctx.lineWidth = isSelected ? 3 : 2;
        ctx.beginPath();
        ctx.arc(pos.x, pos.y, isSelected ? 18 : 14, 0, Math.PI * 2);
        ctx.stroke();
        
        ctx.fillStyle = '#ffffff';
        ctx.font = 'bold 11px Arial';
        ctx.textAlign = 'center';
        ctx.fillText(task.id, pos.x, pos.y + 30);
    });
}

// 绘制已飞路径
function drawFlightPaths() {
    flightPaths.forEach(path => {
        const from = mapCoords(path.from);
        const to = mapCoords(path.to);
        ctx.strokeStyle = 'rgba(76, 175, 80, 0.6)';
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(from.x, from.y);
        ctx.lineTo(to.x, to.y);
        ctx.stroke();
        
        ctx.fillStyle = '#4caf50';
        const dx = to.x - from.x;
        const dy = to.y - from.y;
        const angle = Math.atan2(dy, dx);
        const arrowLen = 10;
        ctx.beginPath();
        ctx.moveTo(to.x, to.y);
        ctx.lineTo(to.x - arrowLen * Math.cos(angle - Math.PI / 6), to.y - arrowLen * Math.sin(angle - Math.PI / 6));
        ctx.lineTo(to.x - arrowLen * Math.cos(angle + Math.PI / 6), to.y - arrowLen * Math.sin(angle + Math.PI / 6));
        ctx.closePath();
        ctx.fill();
    });
}

// 处理 Canvas 点击
function handleCanvasClick(event) {
    if (gameOver) return;
    
    const rect = canvas.getBoundingClientRect();
    const clickX = event.clientX - rect.left;
    const clickY = event.clientY - rect.top;
    
    // 先检测是否点击了禁飞区
    const worldCoords = reverseMapCoords(clickX, clickY);
    for (let zone of noFlyZones) {
        if (pointInPolygon(worldCoords.x, worldCoords.y, zone.polygon)) {
            // 比较 indices 是否相同
            const currentIndices = zone.indices;
            const isSame = selectedNoFlyZoneIndices && 
                           selectedNoFlyZoneIndices[0] === currentIndices[0] && 
                           selectedNoFlyZoneIndices[1] === currentIndices[1];
            
            if (isSame) {
                // 再次点击取消选中
                selectedNoFlyZoneIndices = null;
                highlightDepot = false;
                tasks.forEach(t => t.highlight = false);
                selectedTask = null;
                selectedWire = null;
                document.getElementById('exec-btn').disabled = true;
                document.getElementById('task-info').innerHTML = '请在地图上点击电塔或导线查看信息';
                drawMap();
            } else {
                // 选中禁飞区
                selectedNoFlyZoneIndices = currentIndices;
                highlightDepot = zone.indices[0] === -1 || zone.indices[1] === -1;
                tasks.forEach(t => t.highlight = false);
                if (zone.indices[0] >= 0) {
                    tasks[zone.indices[0]].highlight = true;
                }
                if (zone.indices[1] >= 0) {
                    tasks[zone.indices[1]].highlight = true;
                }
                selectedTask = null;
                selectedWire = null;
                drawMap();
                
                const task1Id = zone.indices[0] >= 0 ? (tasks[zone.indices[0]]?.id || ('任务' + (zone.indices[0] + 1))) : '基地';
                const task2Id = zone.indices[1] >= 0 ? (tasks[zone.indices[1]]?.id || ('任务' + (zone.indices[1] + 1))) : '基地';
                document.getElementById('task-info').innerHTML = `
                    <p><b>类型:</b> <span style="color: #f44336">禁飞区</span></p>
                    <p><b>关联任务:</b> ${task1Id} ↔ ${task2Id}</p>
                    <p><b>说明:</b> <span style="color: #ff9800">禁止在这两个任务之间直飞</span></p>
                `;
            }
            return;
        }
    }
    
    selectedNoFlyZoneIndices = null;
    
    selectedWire = null;
    
    for (let i = tasks.length - 1; i >= 0; i--) {
        const task = tasks[i];
        const pos = mapCoords(task.pos);
        const dist = Math.sqrt((clickX - pos.x) ** 2 + (clickY - pos.y) ** 2);
        
        if (dist < 20) {
            selectTask(task);
            return;
        }
    }
    
    if (Array.isArray(powerEdges)) {
        for (let edge of powerEdges) {
            const startTask = tasks[edge[0]];
            const endTask = tasks[edge[1]];
            if (!startTask || !endTask) continue;
            
            const start = mapCoords(startTask.pos);
            const end = mapCoords(endTask.pos);
            const dist = pointToSegmentDistance(clickX, clickY, start.x, start.y, end.x, end.y);
            
            if (dist < 10) {
                selectWire(edge, startTask, endTask);
                return;
            }
        }
    }
    
    selectedTask = null;
    selectedWire = null;
    document.getElementById('exec-btn').disabled = true;
    document.getElementById('task-info').innerHTML = '请在地图上点击电塔或导线查看信息';
    drawMap();
}

// 选择电塔任务
function selectTask(task) {
    selectedTask = task;
    selectedWire = null;
    drawMap();
    
    document.getElementById('task-info').innerHTML = `
        <p><b>类型:</b> <span style="color: #00bcd4">电塔</span></p>
        <p><b>编号:</b> ${task.id}</p>
        <p><b>坐标:</b> (${task.pos[0].toFixed(1)}, ${task.pos[1].toFixed(1)})</p>
        <p><b>塔高:</b> <span style="color: #ff9800">${task.tower_height}m</span></p>
        <p><b>安全距离:</b> <span style="color: #4caf50">5m</span></p>
        <p><b>最低安全飞行高度:</b> <span style="color: #2196f3">${task.tower_height + 5}m</span></p>
        <p><b>执行耗时:</b> ${task.t_exec}s</p>
        <p><b>管制区距离:</b> ${task.d_zone}m</p>
    `;
    
    if (!doneTaskIds.includes(task.id)) {
        document.getElementById('exec-btn').disabled = false;
        showStatus(`已选中 ${task.id}`, 'primary');
    } else {
        document.getElementById('exec-btn').disabled = true;
        showStatus(`${task.id} 已完成`, 'warning');
    }
}

// 选择导线
function selectWire(edge, startTask, endTask) {
    selectedWire = edge;
    selectedTask = null;
    drawMap();
    
    document.getElementById('task-info').innerHTML = `
        <p><b>类型:</b> <span style="color: #ffeb3b">高压线</span></p>
        <p><b>连接:</b> ${startTask.id} → ${endTask.id}</p>
        <p><b>弧垂高度:</b> <span style="color: #ff9800">${edge[2]}m</span></p>
        <p><b>安全距离:</b> <span style="color: #4caf50">10m</span></p>
        <p><b>最低安全飞行高度:</b> <span style="color: #2196f3">${edge[2] + 10}m</span></p>
    `;
    
    document.getElementById('exec-btn').disabled = true;
    showStatus(`已选中高压线 ${startTask.id} → ${endTask.id}`, 'primary');
}

// 档位选择绑定
document.querySelectorAll('[data-speed]').forEach(btn => {
    btn.onclick = () => {
        document.querySelectorAll('[data-speed]').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
    };
});
document.querySelectorAll('[data-height]').forEach(btn => {
    btn.onclick = () => {
        document.querySelectorAll('[data-height]').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
    };
});

// 检测路径是否穿过禁飞区
function isPathBlocked(fromPos, toPos) {
    if (!blockedArc || !Array.isArray(blockedArc)) return false;
    
    const fromIdx = tasks.findIndex(t => t.pos[0] === fromPos[0] && t.pos[1] === fromPos[1]);
    const toIdx = tasks.findIndex(t => t.pos[0] === toPos[0] && t.pos[1] === toPos[1]);
    
    // 判断起点是否是基地（0,0）
    const isFromDepot = (fromPos[0] === 0 && fromPos[1] === 0);
    // 判断终点是否是基地
    const isToDepot = (toPos[0] === 0 && toPos[1] === 0);
    
    // 禁飞区的两个索引
    const b1 = blockedArc[0];
    const b2 = blockedArc[1];
    
    // 检测：任务间禁飞
    if (fromIdx >= 0 && toIdx >= 0) {
        if ((fromIdx === b1 && toIdx === b2) || (fromIdx === b2 && toIdx === b1)) {
            return true;
        }
    }
    
    // 检测：基地到任务的禁飞（b1或b2为-1表示基地）
    if (isFromDepot && toIdx >= 0) {
        if ((b1 === -1 && b2 === toIdx) || (b2 === -1 && b1 === toIdx)) {
            return true;
        }
    }
    
    // 检测：任务到基地的禁飞
    if (isToDepot && fromIdx >= 0) {
        if ((b1 === -1 && b2 === fromIdx) || (b2 === -1 && b1 === fromIdx)) {
            return true;
        }
    }
    
    return false;
}

// 执行任务
document.getElementById('exec-btn').onclick = async () => {
    if (gameOver || !selectedTask || doneTaskIds.includes(selectedTask.id)) return;
    
    // 检测是否穿过禁飞区
    if (isPathBlocked(lastPos, selectedTask.pos)) {
        showStatus('任务失败：途经禁飞区！', 'danger');
        document.getElementById('task-info').innerHTML = '<p><b style="color:var(--danger)">任务失败：途经禁飞区！</b></p>';
        gameOver = true;
        selectedTask = null;
        document.getElementById('exec-btn').disabled = true;
        return;
    }
    
    // 保存状态以便撤销
    pushState();
    
    const speed = document.querySelector('[data-speed].active').dataset.speed;
    const height = document.querySelector('[data-height].active').dataset.height;
    const execBtn = document.getElementById('exec-btn');
    
    execBtn.disabled = true;
    execBtn.innerHTML = '<span>正在巡检中...</span>';
    showStatus(`正在前往 ${selectedTask.id}...`, 'warning');
    
    try {
        const res = await fetch('/calc-score', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                task_id: selectedTask.id,
                speed: speed,
                height: height,
                used_time: TOTAL_TIME - remainingTime,
                used_power: TOTAL_POWER - remainingPower,
                prev_pos: lastPos,
                step_idx: doneTasks + 1
            })
        });
        const data = await res.json();
        
        setTimeout(() => {
            const failed = updateGameState(data);
            
            flightPaths.push({ from: [...lastPos], to: [...selectedTask.pos] });
            lastPos = selectedTask.pos;
            
            drawMap();
            
            execBtn.innerHTML = '<span>执行巡检任务</span>';
            
            if (!failed) {
                showStatus(`${selectedTask.id} 巡检完成！`, 'success');
            }
            
            const activePoint = document.querySelector('.task.active');
            if (activePoint) {
                activePoint.classList.add('done');
                activePoint.classList.remove('active');
            }
            
            selectedTask = null;
        }, 800);
        
    } catch (error) {
        console.error('Execution failed:', error);
        showStatus('通信故障，请重试', 'danger');
        execBtn.disabled = false;
        execBtn.innerHTML = '<span>执行巡检任务</span>';
    }
};

// 更新游戏状态
function updateGameState(data) {
    const rawRemainingPower = data.E_rem;
    const rawRemainingTime = TOTAL_TIME - data.t_total;
    
    totalScore += data.S;
    remainingPower = rawRemainingPower;
    remainingTime = Math.max(0, TOTAL_TIME - data.t_total);
    
    doneTasks++;
    doneTaskIds.push(data.task_id || (selectedTask ? selectedTask.id : ''));
    
    document.getElementById('total-score').innerText = totalScore.toFixed(2);
    
    const powerPercent = (remainingPower / TOTAL_POWER * 100).toFixed(1);
    document.getElementById('power').innerText = powerPercent + '%';
    
    const timePercent = (remainingTime / TOTAL_TIME * 100).toFixed(1);
    document.getElementById('time').innerText = timePercent + '%';
    
    document.getElementById('done').innerText = `${doneTasks}/${TOTAL_TASKS}`;
    
    currentWindSpeed = data.current_vw || 8;
    document.getElementById('wind-speed').innerText = currentWindSpeed + 'm/s';
    
    if (remainingPower < TOTAL_POWER * 0.2) document.getElementById('power-pill').classList.add('danger');
    if (remainingTime < TOTAL_TIME * 0.2) document.getElementById('time-pill').classList.add('warning');
    
    showScoreAnalysis(data);
    
    if (data.collision) {
        gameOver = true;
        selectedTask = null;
        document.getElementById('exec-btn').disabled = true;
        document.getElementById('task-info').innerHTML = '<p><b style="color:var(--danger)">任务失败：撞上了电塔或高压线！</b></p>';
        showStatus('任务失败：碰撞！', 'danger');
        return true;
    }
    
    if (rawRemainingPower <= 0 || rawRemainingTime <= 0) {
        gameOver = true;
        selectedTask = null;
        document.getElementById('exec-btn').disabled = true;
        document.getElementById('task-info').innerHTML = '<p><b style="color:var(--danger)">任务失败：电量或时间已耗尽，请查看 COPT 最优解。</b></p>';
        showStatus('游戏失败，请查看最优解。', 'danger');
        return true;
    }
    
    return false;
}

// 显示评分分析图表
function showScoreAnalysis(data) {
    const scoreCard = document.getElementById('score-card');
    scoreCard.style.display = 'block';
    
    let riskInfo = '';
    if (data.risk > 0) {
        riskInfo = `<p style="color: #ff9800;">高压线风险: ${(data.risk * 100).toFixed(0)}%</p>`;
    }
    
    document.getElementById('score-info').innerHTML = `
        <p>本次任务得分: <b style="color:var(--primary-blue); font-size:1.2rem;">${data.S.toFixed(2)}</b></p>
        ${riskInfo}
        <p>当前风速: ${data.current_vw}m/s</p>
    `;
    
    const ctx = document.getElementById('scoreChart').getContext('2d');
    if (scoreChart) scoreChart.destroy();
    
    scoreChart = new Chart(ctx, {
        type: 'radar',
        data: {
            labels: ['效率 (Eff)', '安全 (Saf)', '弹性 (Res)'],
            datasets: [{
                label: '评分维度',
                data: [data.eff, data.saf, data.res],
                backgroundColor: 'rgba(0, 210, 255, 0.2)',
                borderColor: 'rgba(0, 210, 255, 1)',
                pointBackgroundColor: 'rgba(0, 210, 255, 1)',
                borderWidth: 2
            }]
        },
        options: {
            scales: {
                r: {
                    beginAtZero: true,
                    max: 1,
                    ticks: { display: false },
                    grid: { color: 'rgba(255, 255, 255, 0.1)' },
                    angleLines: { color: 'rgba(255, 255, 255, 0.1)' }
                }
            },
            plugins: {
                legend: { display: false }
            }
        }
    });
}

// 获取 COPT 最优解
const modal = document.getElementById('optimal-modal');
const closeModal = document.querySelector('.close-modal');

function sleep(ms) {
    return new Promise(resolve => setTimeout(resolve, ms));
}

document.getElementById('optimal-btn').onclick = async () => {
    modal.style.display = 'flex';
    const content = document.getElementById('optimal-content');
    content.innerHTML = '<p>正在获取 COPT 最优决策（页面可继续操作）...</p><div class="loading-spinner"></div>';
    
    try {
        let data = null;
        const maxRetry = 60;
        for (let i = 0; i < maxRetry; i++) {
            const res = await fetch('/get-optimal');
            const payload = await res.json();
            
            if (payload.status === 'ready') {
                data = payload.data;
                break;
            }
            if (payload.status === 'error') {
                throw new Error(payload.message || '后台求解失败');
            }
            
            content.innerHTML = `<p>后台正在计算最优解...（${i + 1}/${maxRetry}）</p><div class="loading-spinner"></div>`;
            await sleep(1500);
        }
        
        if (!data) {
            throw new Error('求解耗时较长，请稍后重试');
        }
        
        let paramsHtml = '<table style="width:100%; margin-top:15px; border-collapse:collapse;">';
        paramsHtml += '<tr style="border-bottom:1px solid var(--border-color); color:var(--text-dim);"><th>步骤</th><th>速度</th><th>高度</th></tr>';
        data.opt_discrete_choice.forEach(p => {
            paramsHtml += `<tr style="border-bottom:1px solid rgba(255,255,255,0.05); text-align:center;">
                <td>${p.step}</td>
                <td><span style="color: var(--primary-blue)">${p.speed_select}</span></td>
                <td><span style="color: var(--accent-green)">${p.height_select}</span></td>
            </tr>`;
        });
        paramsHtml += '</table>';
        
        content.innerHTML = `
            <div style="background:rgba(0,210,255,0.1); padding:15px; border-radius:8px; margin-bottom:15px;">
                <p><b>最优总评分:</b> <span style="color: var(--primary-blue); font-size: 1.4rem;">${data.total_S.toFixed(2)}</span></p>
                <p><b>最优路径:</b> <span style="color: var(--success)">${data.opt_task_order.join(' → ')}</span></p>
            </div>
            <p><b>各阶段最优配置:</b></p>
            ${paramsHtml}
        `;
    } catch (error) {
        content.innerHTML = `<p style="color:var(--danger)">计算失败：${error.message}</p>`;
    }
};

closeModal.onclick = () => modal.style.display = 'none';
window.onclick = (event) => { if (event.target == modal) modal.style.display = 'none'; };

// 辅助函数
function showStatus(msg, type) {
    const statusMsg = document.getElementById('status-msg');
    statusMsg.innerText = msg;
    statusMsg.style.color = `var(--${type})`;
}

function closeTutorial() {
    document.getElementById('tutorial').style.display = 'none';
}

// 初始化
init();
