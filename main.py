# 导入核心库
import coptpy as cp
from coptpy import COPT
import math
import random
import pandas as pd
import warnings
warnings.filterwarnings('ignore')  # 忽略无关警告，提升游戏化展示体验

def init_game_params():
    """
    初始化游戏化核心参数（玩家可见+后台计算）
    返回值：
        discrete_params: 玩家可操作的离散参数（速度档/高度档）
        fixed_params: 后台固定参数（PPT目标函数核心参数）
    """
    # ========== 玩家可操作的离散参数（游戏内展示为按钮选项） ==========
    discrete_params = {
        # 速度档：键=玩家看到的选项，值=(实际速度m/s, 功耗系数)
        # 游戏化逻辑：高速更耗电（功耗系数>1），低速省电但耗时久
        'speed': {
            '低速': (5, 1.0),    # 低速：5m/s，最省电
            '中速': (10, 2.5),   # 中速：10m/s，耗电明显提升
            '高速': (15, 4.0)    # 高速：15m/s，耗电最高
        },
        # 高度档：键=玩家看到的选项，值=(实际飞行高度, 功耗系数)
        # 游戏化逻辑：高度越高，安全风险越低，但功耗也越高
        'height': {
            '基础档': (20, 1.0),    # 基础档：20米，无额外功耗
            '安全档': (25, 1.05),   # 安全档：25米，+5% 功耗
            '最优档': (30, 1.10)    # 最优档：30米，+10% 功耗
        }
    }

    # ========== 后台固定参数（PPT目标函数核心，不暴露给玩家） ==========
    fixed_params = {
        'Q': 360000,            # 电池总能量（焦耳）：游戏内显示为「电池容量」
        'P_e_base': 200,        # 基础电机功率（瓦特）：后台计算功耗的基准
        'P_exec_base': 120,     # 任务执行功率（瓦特）：执行阶段固定功率，不受速度档影响
        't_max': 3000,          # 最大允许总时间（秒）：游戏关卡时间限制（40分钟）
        'h_min': 10,            # 最低安全高度（米）：高度档的计算基准
        'N_total': 6,           # 总任务数：初级关卡6个任务，可按难度调整
        'w0': [0.6, 0.3, 0.1],  # 初始权重：[效率, 安全, 弹性]（PPT核心）
        'k1': 0.5,              # 低电量惩罚系数：电量不足时安全评分降低
        'k2': 0.3,              # 管制区惩罚系数：距离管制区近时安全评分降低
        'k3': 0.4,              # 风速惩罚系数：风速大时安全评分降低
        'k4': 0.6,              # 碰撞风险惩罚系数：游戏内障碍物触发
        'beta_buffer_ratio': 0.2,# 高度缓冲带比例：安全高度的冗余计算
        'vw': 8,                # 风速（m/s）：游戏内「天气」变量，可随机变化
        'wind_dir': 1.0,        # 风向系数：1.0为逆风，增加飞行阻力
        't_risk': 0             # 碰撞风险时长：游戏内障碍物关卡可设为>0
    }
    return discrete_params, fixed_params

# 初始化默认参数（供模块内函数复用）
discrete_params, fixed_params = init_game_params()

def generate_game_tasks(N_total, takeoff_pos=(0, 0), task_pos_range=(1000, 1000)):
    """
    生成游戏化巡检任务列表（随机任务版）
    参数：
        N_total: 任务数
        takeoff_pos: 基地坐标，默认(0,0)
        task_pos_range: 任务随机范围，(x最大绝对值, y最大绝对值)
    返回值：
        task_list: 任务列表，包含每个任务的核心参数
    """
    x_span, y_span = task_pos_range
    x_span = max(1, int(abs(x_span)))
    y_span = max(1, int(abs(y_span)))
    min_dist = max(5, int(min(x_span, y_span) * 0.2))
    used_positions = []
    task_list = []

    for i in range(1, max(0, N_total) + 1):
        pos = None
        for _ in range(200):
            candidate = (
                round(random.uniform(-x_span, x_span), 2),
                round(random.uniform(-y_span, y_span), 2)
            )
            # 避免任务点过近/与基地重合，保证地图可读性
            if math.hypot(candidate[0] - takeoff_pos[0], candidate[1] - takeoff_pos[1]) < min_dist:
                continue
            if any(math.hypot(candidate[0] - p[0], candidate[1] - p[1]) < min_dist for p in used_positions):
                continue
            pos = candidate
            break
        if pos is None:
            # 若随机采样未命中，退化为当前点（仍保证流程可用）
            pos = (
                round(random.uniform(-x_span, x_span), 2),
                round(random.uniform(-y_span, y_span), 2)
            )
        used_positions.append(pos)
        task_list.append({
            'id': f"任务{i}",
            'pos': pos,
            'tower_height': random.randint(18, 25),  # 电塔高度 18-25米
            't_exec': random.randint(300, 300),
            'd_zone': random.randint(10, 30)
        })

    return task_list


def build_power_network(task_list, max_degree=3):
    """
    构建高压线网络 - 使用最小生成树简化版
    参数：
        task_list: 任务列表（含pos和tower_height）
        max_degree: 每个节点最大度数
    返回值：
        power_edges: 高压线列表，每条边为(start_idx, end_idx, sag_height)
    """
    n = len(task_list)
    if n <= 1:
        return []
    
    # 计算所有边的距离
    edges = []
    for i in range(n):
        for j in range(i + 1, n):
            dist = calc_distance(task_list[i]['pos'], task_list[j]['pos'])
            edges.append((dist, i, j))
    
    # 按距离排序
    edges.sort()
    
    # Kruskal算法构建最小生成树
    parent = list(range(n))
    def find(u):
        while parent[u] != u:
            parent[u] = parent[parent[u]]
            u = parent[u]
        return u
    
    def union(u, v):
        u_root = find(u)
        v_root = find(v)
        if u_root == v_root:
            return False
        parent[v_root] = u_root
        return True
    
    degree = [0] * n
    power_edges = []
    
    for dist, i, j in edges:
        if degree[i] < max_degree and degree[j] < max_degree and union(i, j):
            sag_height = random.randint(12, 20)  # 导线弧垂高度 12-20米
            power_edges.append((i, j, sag_height))
            degree[i] += 1
            degree[j] += 1
            if len(power_edges) == n - 1:
                break
    
    return power_edges


def select_no_fly_zone(task_list, power_edges):
    """
    选择阻断型禁飞区
    参数：
        task_list: 任务列表
        power_edges: 高压线边列表
    返回值：
        blocked_arc: 阻断的边 (i, j) 或 None
    """
    n = len(task_list)
    existing = set()
    for i, j, _ in power_edges:
        existing.add((i, j))
        existing.add((j, i))
    
    candidates = [(i, j) for i in range(n) for j in range(n) if i != j and (i, j) not in existing]
    if candidates:
        return random.choice(candidates)
    return None


def segments_intersect(a, b, c, d):
    """检测两线段是否相交（快速排斥实验+跨立实验）"""
    def orient(p, q, r):
        return (q[0]-p[0])*(r[1]-p[1]) - (r[0]-p[0])*(q[1]-p[1])
    o1 = orient(a, b, c)
    o2 = orient(a, b, d)
    o3 = orient(c, d, a)
    o4 = orient(c, d, b)
    return (o1*o2 < 0) and (o3*o4 < 0)

def polygon_intersects_segment(polygon, seg_start, seg_end):
    """检测多边形是否与线段相交"""
    n = len(polygon)
    for i in range(n):
        p1 = polygon[i]
        p2 = polygon[(i+1) % n]
        if segments_intersect(seg_start, seg_end, p1, p2):
            return True
    return False

def point_in_polygon(pt, polygon):
    """使用射线法判断点是否在多边形内部"""
    x, y = pt
    n = len(polygon)
    inside = False
    for i in range(n):
        j = (i + 1) % n
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi) + xi):
            inside = not inside
    return inside

def point_segment_distance(p, a_seg, b_seg):
    """计算点到线段的距离"""
    px, py = p
    ax, ay = a_seg
    bx, by = b_seg
    dx = bx - ax
    dy = by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px-ax, py-ay)
    t = ((px-ax)*dx + (py-ay)*dy) / (dx*dx + dy*dy)
    if t < 0:
        t = 0
    if t > 1:
        t = 1
    nx = ax + t*dx
    ny = ay + t*dy
    return math.hypot(px-nx, py-ny)

def validate_no_fly_zone(points, power_edges, blocked_arc, polygon, margin_factor=1.5):
    """
    检查禁飞区是否合理：
    - 多边形内部不能包含其他任务点（除了禁飞区关联的两个点）
    - 多边形不能与任何高压线线段或其他任务点连线相交
    - 多边形中心到其他任务点或任何线段的最短距离 >= 多边形外接圆半径 * margin_factor
    返回 True 表示合理
    """
    if not polygon:
        return True  # 无禁飞区一定合理
    
    # 计算多边形中心和外接圆半径（近似为重心到顶点的最大距离）
    cx = sum(v[0] for v in polygon) / len(polygon)
    cy = sum(v[1] for v in polygon) / len(polygon)
    max_r = max(math.hypot(v[0]-cx, v[1]-cy) for v in polygon)
    safe_dist = max_r * margin_factor
    
    # 获取禁飞区涉及的两个任务点索引
    i, j = blocked_arc
    
    # 1. 检查其他任务点是否位于多边形内部或距离过近
    for idx, pt in enumerate(points):
        if idx == i or idx == j:
            continue  # 跳过禁飞区涉及的点
        # 点在多边形内？
        if point_in_polygon(pt, polygon):
            return False
        # 距离多边形中心过近
        if math.hypot(pt[0]-cx, pt[1]-cy) < safe_dist:
            return False
    
    # 2. 检查所有高压线是否与多边形相交或距离过近
    for (a, b, _) in power_edges:
        p1 = points[a]
        p2 = points[b]
        if polygon_intersects_segment(polygon, p1, p2):
            return False
        
        dist = point_segment_distance((cx, cy), p1, p2)
        if dist < safe_dist:
            return False
    
    # 3. 检查所有任务点连线是否与多边形相交或距离过近
    n_points = len(points)
    for a in range(n_points):
        for b in range(a+1, n_points):
            # 跳过禁飞区本身
            if j != -1 and ((a == i and b == j) or (a == j and b == i)):
                continue
            p1 = points[a]
            p2 = points[b]
            if polygon_intersects_segment(polygon, p1, p2):
                return False
            
            dist = point_segment_distance((cx, cy), p1, p2)
            if dist < safe_dist:
                return False
    
    # 4. 检查所有基地-任务点连线
    depot = (0, 0)
    for a in range(n_points):
        # 如果禁飞区是基地-任务，跳过该连线
        if j == -1 and a == i:
            continue
        if i == -1 and a == j:
            continue
        
        p1 = depot
        p2 = points[a]
        if polygon_intersects_segment(polygon, p1, p2):
            return False
        
        dist = point_segment_distance((cx, cy), p1, p2)
        if dist < safe_dist:
            return False
    
    return True

def generate_hexagon_vertices(cx, cy, radius):
    """生成正六边形顶点（逆时针）"""
    vertices = []
    for k in range(6):
        angle = (k / 6) * 2 * math.pi
        x = cx + radius * math.cos(angle)
        y = cy + radius * math.sin(angle)
        vertices.append([x, y])
    return vertices

def generate_elongated_polygon(cx, cy, radius, angle_rad):
    """生成沿指定方向拉伸的多边形（用于禁飞区）"""
    vertices = []
    num_vertices = 8
    for k in range(num_vertices):
        theta = (k / num_vertices) * 2 * math.pi
        stretch = 1.0 if (k % 2 == 0) else 0.4
        r = radius * stretch
        x = cx + r * math.cos(theta + angle_rad)
        y = cy + r * math.sin(theta + angle_rad)
        vertices.append([x, y])
    return vertices

def generate_game_scenario(n_tasks=6, max_attempts=10):
    """
    生成完整的游戏场景（任务点、高压线、禁飞区）
    返回: (task_list, power_edges, blocked_arc, no_fly_polygon)
        task_list: 任务点列表
        power_edges: 高压线边列表 [(i, j, sag), ...]
        blocked_arc: (i, j) 或 None
        no_fly_polygon: 六边形顶点列表 [[x,y],...] 或 None
    """
    for attempt in range(max_attempts):
        task_list = generate_game_tasks(n_tasks, takeoff_pos=(0,0), task_pos_range=(1000,1000))
        points = [t['pos'] for t in task_list]
        
        power_edges = build_power_network(task_list)
        
        existing = set()
        for i, j, _ in power_edges:
            existing.add((i, j))
            existing.add((j, i))
        
        if power_edges:
            total_len = sum(math.hypot(points[i][0]-points[j][0], points[i][1]-points[j][1]) for i,j,_ in power_edges)
            avg_len = total_len / len(power_edges)
        else:
            avg_len = 0
        
        threshold = max(80, avg_len * 1.2) if avg_len > 0 else 200
        
        candidates = []
        for i in range(n_tasks):
            for j in range(i+1, n_tasks):
                if (i, j) in existing or (j, i) in existing:
                    continue
                dist = math.hypot(points[i][0]-points[j][0], points[i][1]-points[j][1])
                if dist < threshold and dist > 30:
                    candidates.append((i, j, dist))
        
        if candidates:
            # 尝试多个候选（打乱顺序，避免总是选同一个）
            shuffled_candidates = candidates.copy()
            random.shuffle(shuffled_candidates)
            for i, j, dist in shuffled_candidates:
                # 尝试不同大小的禁飞区，从大到小
                for radius_factor in [0.30, 0.25, 0.20, 0.15, 0.10]:
                    radius = dist * radius_factor
                    cx = (points[i][0] + points[j][0]) / 2
                    cy = (points[i][1] + points[j][1]) / 2
                    vertices = generate_hexagon_vertices(cx, cy, radius)
                    if validate_no_fly_zone(points, power_edges, (i, j), vertices):
                        return task_list, power_edges, (i, j), vertices
        
        # 尝试基地-任务候选
        depot = (0, 0)
        base_candidates = []
        for idx in range(n_tasks):
            if (idx, -1) in existing or (-1, idx) in existing:
                continue
            dist = math.hypot(points[idx][0] - depot[0], points[idx][1] - depot[1])
            if dist < threshold and dist > 30:
                base_candidates.append((idx, dist))
        
        if base_candidates:
            random.shuffle(base_candidates)
            for idx, dist in base_candidates:
                # 尝试不同大小的禁飞区，从大到小
                for radius_factor in [0.30, 0.25, 0.20, 0.15, 0.10]:
                    radius = dist * radius_factor
                    cx = (depot[0] + points[idx][0]) / 2
                    cy = (depot[1] + points[idx][1]) / 2
                    vertices = generate_hexagon_vertices(cx, cy, radius)
                    
                    # 快速检查高压线相交
                    intersects = False
                    for p, q, _ in power_edges:
                        if polygon_intersects_segment(vertices, points[p], points[q]):
                            intersects = True
                            break
                    if not intersects and validate_no_fly_zone(points, power_edges, (idx, -1), vertices):
                        return task_list, power_edges, (idx, -1), vertices
    
    # 全部尝试失败，返回无禁飞区的场景
    task_list = generate_game_tasks(n_tasks, takeoff_pos=(0,0), task_pos_range=(1000,1000))
    power_edges = build_power_network(task_list)
    return task_list, power_edges, None, None


def point_to_segment_distance(point, seg_start, seg_end):
    """计算点到线段的距离"""
    px, py = point
    x1, y1 = seg_start
    x2, y2 = seg_end
    
    line_len_sq = (x2 - x1)**2 + (y2 - y1)**2
    if line_len_sq == 0:
        return math.hypot(px - x1, py - y1)
    
    t = max(0, min(1, ((px - x1) * (x2 - x1) + (py - y1) * (y2 - y1)) / line_len_sq))
    proj_x = x1 + t * (x2 - x1)
    proj_y = y1 + t * (y2 - y1)
    
    return math.hypot(px - proj_x, py - proj_y)


def compute_segment_risk(start_pos, end_pos, fly_height, task_list, power_edges):
    """
    计算飞行段的风险
    参数：
        start_pos, end_pos: 飞行起点和终点
        fly_height: 飞行高度
        task_list: 任务列表
        power_edges: 高压线列表
    返回值：
        (risk, collision)
        risk: 风险值 0-1
        collision: 是否碰撞（True/False）
    """
    max_risk = 0.0
    safe_margin_tower = 5  # 电塔安全距离
    safe_margin_wire = 10   # 导线安全距离
    
    # 检查沿途电塔风险
    for task in task_list:
        tower_pos = task['pos']
        tower_h = task['tower_height']
        dist_h = point_to_segment_distance(tower_pos, start_pos, end_pos)
        if dist_h < 50:  # 只检查附近的塔
            if fly_height <= tower_h:
                return 1.0, True  # 碰撞
            if fly_height < tower_h + safe_margin_tower:
                risk = (tower_h + safe_margin_tower - fly_height) / safe_margin_tower
                max_risk = max(max_risk, risk)
    
    # 检查导线风险
    for i, j, sag_h in power_edges:
        wire_start = task_list[i]['pos']
        wire_end = task_list[j]['pos']
        # 计算两个线段的最短距离（简化为点到线段）
        dist1 = point_to_segment_distance(start_pos, wire_start, wire_end)
        dist2 = point_to_segment_distance(end_pos, wire_start, wire_end)
        dist_h = min(dist1, dist2)
        if dist_h < 50:
            if fly_height <= sag_h:
                return 1.0, True  # 碰撞
            if fly_height < sag_h + safe_margin_wire:
                risk = (sag_h + safe_margin_wire - fly_height) / safe_margin_wire
                max_risk = max(max_risk, risk)
    
    return min(1.0, max_risk), False


# 生成默认任务（供模块内函数复用）
task_list = generate_game_tasks(fixed_params['N_total'], takeoff_pos=(0, 0), task_pos_range=(1000, 1000))



# ========== 工具函数：基础计算 ==========
def calc_distance(pos1, pos2):
    """计算两点间欧氏距离（米）：游戏内显示为「飞行距离」"""
    return round(math.hypot(pos1[0]-pos2[0], pos1[1]-pos2[1]), 2)

def get_discrete_value(discrete_dict, select_key):
    """从离散参数中获取实际数值（玩家选档→后台计算）"""
    if select_key not in discrete_dict:
        raise ValueError(f"请选择有效参数：{list(discrete_dict.keys())}")
    return discrete_dict[select_key]

# ========== PPT核心函数：动态权重调整 ==========
def adjust_weights(vw, E_used, t_ratio, w0):
    """
    复用PPT的动态权重调整逻辑
    参数：
        vw: 风速，E_used: 电量使用比例，t_ratio: 时间进度，w0: 初始权重
    返回值：
        归一化后的动态权重 [w1, w2, w3]
    """
    w1, w2, w3 = w0
    # 风速影响：风速>10时，安全权重提升，效率权重降低
    if vw > 10:
        w2 = min(0.6, w2 + 0.005 * vw)
        w1 = max(0, w1 - 0.003 * vw)
    # 电量影响：电量使用>50%时，安全权重提升，效率权重降低
    if E_used > 0.5:
        w2 = min(0.5, w2 + 0.2 * E_used)
        w1 = w1 * (1 - E_used)
    # 时间影响：时间进度>70%时，弹性权重提升，效率权重降低
    if t_ratio > 0.7:
        w3 = min(0.3, w3 + 0.2 * t_ratio)
        w1 = w1 * (1 - t_ratio)
    # 权重归一化（确保和为1）
    w1, w2, w3 = max(0, w1), max(0, w2), max(0, w3)
    total = w1 + w2 + w3
    return [round(w/total, 4) for w in [w1, w2, w3]] if total>0 else [1/3, 1/3, 1/3]

# ========== PPT核心函数：效率指标计算 ==========
def compute_efficiency(t_mission, t_max, n_covered, N_total, T_available):
    """
    效率指标 = 0.5*时间效率 + 0.3*任务完成效率 + 0.2*资源效率
    游戏内显示为「效率分」（0-1），越高表示时间/资源利用越优
    """
    time_eff = max(0, round(1 - t_mission / t_max, 4)) if t_max > 0 else 0
    cover_eff = max(0, round(n_covered / N_total, 4)) if N_total > 0 else 0
    resource_eff = max(0, round(T_available / (360000/200), 4)) if T_available > 0 else 0
    beta = [0.5, 0.3, 0.2]
    return round(beta[0]*time_eff + beta[1]*cover_eff + beta[2]*resource_eff, 4)

# ========== PPT核心函数：安全指标计算 ==========
def compute_safety(vw, E_used, h, h_min, d_zone, t_risk, wind_dir,
                   k1, k2, k3, k4, beta_buffer_ratio, w2_current):
    """
    安全指标 = (最大安全值 - 惩罚值) / 最大安全值
    游戏内显示为「安全分」（0-1），触发硬约束时直接为0
    硬约束：管制区距离<2米/电量用尽/高度不足/碰撞风险>3秒
    """
    if d_zone < 2 or E_used >= 1 or h < h_min or t_risk > 3:
        return 0.0
    penalty = 0.0
    # 低电量惩罚：电量使用>80%时触发
    if E_used > 0.8:
        penalty += k1 * E_used
    # 管制区+高度惩罚：距离管制区近/高度低时触发
    zone_risk = round((5 - d_zone) / 3, 4) if d_zone < 5 else 0
    beta_buffer = beta_buffer_ratio * h_min
    height_risk = round((h_min + beta_buffer - h) / beta_buffer, 4) if (h < h_min + beta_buffer and beta_buffer>0) else 0
    penalty += k2 * (zone_risk + height_risk)
    # 风速惩罚：风速>10时加倍
    weather_pen = k3 * vw * wind_dir
    if vw > 10:
        weather_pen *= 2
    penalty += weather_pen
    # 碰撞风险惩罚
    penalty += k4 * t_risk
    # 计算安全评分
    P_max = 10 * (1 - w2_current)
    return round(max(0, (P_max - penalty)/P_max), 4) if P_max>0 else 0.0

# ========== PPT核心函数：弹性指标计算 ==========
def compute_resilience(E_rem_ratio, t_rem_ratio):
    """
    弹性指标 = 重调度成功率 × (1 - 时间变化率)
    游戏内显示为「容错率」（0-1），越高表示应对突发情况的能力越强
    """
    delta_s = round((E_rem_ratio + t_rem_ratio) / 2, 4)  # 重调度成功率
    delta_t = round(1 - t_rem_ratio, 4)                  # 时间变化率
    return round(max(0, min(1, delta_s * (1 - delta_t))), 4)

# ========== 游戏化核心：单任务S值计算 ==========
def calc_task_S_game(discrete_params, fixed_params, task, prev_pos, t_used_prev, E_rem_prev,
                     speed_select, height_select, task_list=None, power_edges=None, step_idx=1, total_tasks=6):
    """
    计算单个任务的综合评分S（游戏化适配版）
    参数：
        speed_select: 玩家选择的速度档（低速/中速/高速）
        height_select: 玩家选择的高度档（基础档/安全档/最优档）
        task_list: 任务列表（用于风险计算）
        power_edges: 高压线列表（用于风险计算）
        step_idx: 当前步骤索引（用于动态风速）
        total_tasks: 总任务数
    返回值：
        包含评分、离散选择、详细参数的字典（游戏内展示用）
    """
    # 1. 玩家选档→后台数值转换
    v_fly, speed_power_coeff = get_discrete_value(discrete_params['speed'], speed_select);
    h, height_power_coeff = get_discrete_value(discrete_params['height'], height_select);  # 获取高度和高度功耗系数
    P_e_fly = fixed_params['P_e_base'] * speed_power_coeff * height_power_coeff  # 飞行功率 = 基础功率 * 速度系数 * 高度系数
    P_exec = fixed_params.get('P_exec_base', fixed_params['P_e_base']);  # 执行功率（固定）
    
    power_coeff = speed_power_coeff  # 兼容旧代码，返回时还用这个变量名

    # 2. 动态风速：半程后风速从8提升到15
    if step_idx > total_tasks / 2:
        current_vw = 15
    else:
        current_vw = 8

    # 3. 基础物理量计算（游戏内隐藏，仅展示结果）
    dist = calc_distance(prev_pos, task['pos'])  # 飞行距离
    t_fly = round(dist / v_fly, 2) if v_fly > 0 else 0  # 飞行耗时
    E_fly = round(P_e_fly * t_fly, 2)  # 飞行电量消耗
    E_exec = round(P_exec * task['t_exec'], 2)  # 执行电量消耗
    # 累计耗时/剩余电量（游戏内顶部UI实时展示）
    t_total = round(t_used_prev + t_fly + task['t_exec'], 2)
    E_rem = round(E_rem_prev - E_fly - E_exec, 2)
    E_rem = max(E_rem, 0)  # 电量不能为负，游戏内触发低电量告警
    E_used = round(1 - (E_rem / fixed_params['Q']), 4) if fixed_params['Q']>0 else 1
    t_ratio = round(t_total / fixed_params['t_max'], 4) if fixed_params['t_max']>0 else 1

    # 4. 计算高压线风险
    risk = 0.0
    collision = False
    if task_list is not None and power_edges is not None:
        risk, collision = compute_segment_risk(prev_pos, task['pos'], h, task_list, power_edges)

    # 5. PPT目标函数：三大子指标计算
    w_adj = adjust_weights(current_vw, E_used, t_ratio, fixed_params['w0'])  # 动态权重
    T_available = round(E_rem / P_exec, 2) if P_exec > 0 else 0  # 剩余可用执行时间
    eff = compute_efficiency(t_total, fixed_params['t_max'], 1, fixed_params['N_total'], T_available)  # 效率分
    
    # 安全分考虑高压线风险
    base_saf = compute_safety(current_vw, E_used, h, fixed_params['h_min'], task['d_zone'],
                              fixed_params['t_risk'], fixed_params['wind_dir'],
                              fixed_params['k1'], fixed_params['k2'], fixed_params['k3'],
                              fixed_params['k4'], fixed_params['beta_buffer_ratio'], w_adj[1])
    saf = max(0.0, base_saf * (1 - risk))
    
    E_rem_ratio = round(E_rem / fixed_params['Q'], 4)
    t_rem_ratio = round((fixed_params['t_max'] - t_total) / fixed_params['t_max'], 4) if fixed_params['t_max']>0 else 0
    res = compute_resilience(E_rem_ratio, t_rem_ratio)  # 弹性分

    # 6. 综合评分S（游戏内核心评分，0-1）
    S = round(w_adj[0]*eff + w_adj[1]*saf + w_adj[2]*res, 4)

    # 7. 返回游戏化参数结果（适配前端展示）
    return {
        # 玩家选择的离散参数（游戏内显示「你的选择」）
        'speed_select': speed_select,
        'height_select': height_select,
        # 核心评分（游戏内大号字体展示）
        'S': S,
        'w_adj': w_adj,  # 动态权重（游戏内可展示「权重变化」）
        'eff': eff, 'saf': saf, 'res': res,  # 三项子评分（分栏展示）
        # 详细参数（游戏内「详情面板」展示）
        'dist': dist, 'v_fly': v_fly, 'h': h, 'power_coeff': power_coeff,
        't_fly': t_fly, 't_exec': task['t_exec'], 't_total': t_total,
        'E_fly': E_fly, 'E_rem': E_rem, 'E_used': E_used,
        'E_rem_ratio': E_rem_ratio, 't_rem_ratio': t_rem_ratio,
        'current_vw': current_vw,  # 当前风速
        'risk': risk,  # 高压线风险
        'collision': collision  # 是否碰撞
    }

def solve_opt_task_order_game(discrete_params, fixed_params, task_list, takeoff_pos=(0, 0), power_edges=None, blocked_arc=None):
    """
    游戏化COPT全局最优求解（路径版）
    核心：从基地出发访问全部任务，联合优化任务顺序与离散参数，最大化总综合评分S
    返回值：全局最优结果（任务顺序+操作档位+详细参数）
    """
    N = len(task_list)
    if N == 0:
        return {
            'solve_status': '游戏化最优解',
            'total_S': 0,
            'total_t': 0,
            'total_E_used': 0,
            'opt_task_order': [],
            'opt_discrete_choice': [],
            'step_game_params': []
        }

    # 1. 初始化COPT环境与模型
    env = cp.Envr()
    model = env.createModel("UAV_Game_Task_Order_Opt")
    model.objSense = COPT.MAXIMIZE  # 目标：最大化总S评分

    task_ids = list(range(N))
    depot = -1
    from_nodes = [depot] + task_ids
    arcs = [(i, j) for i in from_nodes for j in task_ids if i != j]
    
    # 移除阻断边（双向）
    if blocked_arc is not None:
        i_block, j_block = blocked_arc
        arcs = [(i, j) for i, j in arcs if not ((i == i_block and j == j_block) or (i == j_block and j == i_block))]

    speed_keys = list(discrete_params['speed'].keys())  # 速度档列表
    height_keys = list(discrete_params['height'].keys())  # 高度档列表
    S_speed = {k: discrete_params['speed'][k] for k in speed_keys}
    S_height = {k: discrete_params['height'][k] for k in height_keys}

    # 2. 定义COPT决策变量（路径+离散参数）
    # 2.1 路径变量：y[i,j]=1 表示从节点i飞往任务j（i可为基地或任务）
    y = {(i, j): model.addVar(vtype=COPT.BINARY, name=f"y_{i}_{j}") for i, j in arcs}
    # 2.2 每个任务的速度档/高度档选择变量
    s = {(j, k): model.addVar(vtype=COPT.BINARY, name=f"s_{j}_{k}") for j in task_ids for k in range(len(speed_keys))}
    h = {(j, m): model.addVar(vtype=COPT.BINARY, name=f"h_{j}_{m}") for j in task_ids for m in range(len(height_keys))}
    # 2.3 MTZ顺序变量（用于消除子回路）
    u = {j: model.addVar(lb=1, ub=N, vtype=COPT.CONTINUOUS, name=f"u_{j}") for j in task_ids}
    # 2.4 辅助变量：总S评分、累计耗时、累计电量消耗
    S_total = model.addVar(lb=0, ub=N * 1, vtype=COPT.CONTINUOUS, name="S_total")
    t_total = model.addVar(lb=0, ub=fixed_params['t_max'], vtype=COPT.CONTINUOUS, name="t_total")
    E_total_used = model.addVar(lb=0, ub=fixed_params['Q'], vtype=COPT.CONTINUOUS, name="E_total_used")

    # 3. 添加约束条件
    # 3.1 每个任务必须且仅能被访问一次（一个入边）
    for j in task_ids:
        model.addConstr(cp.quicksum(y[i, j] for i, jj in arcs if jj == j) == 1, name=f"in_{j}")
    # 3.2 基地只发出一条边（确定首任务）
    model.addConstr(cp.quicksum(y[depot, j] for i, j in arcs if i == depot) == 1, name="depot_out")
    # 3.3 每个任务至多发出一条边（形成单链）
    for i in task_ids:
        model.addConstr(cp.quicksum(y[i, j] for ii, j in arcs if ii == i) <= 1, name=f"out_{i}")
    # 3.4 任务间边数量固定为N-1（访问N个任务的一条路径）
    model.addConstr(
        cp.quicksum(y[i, j] for i, j in arcs if i != depot) == N - 1,
        name="task_arc_count"
    )
    # 3.5 MTZ消环约束（防止出现与基地无关的子回路）
    for i, j in arcs:
        if i != depot and i != j:
            model.addConstr(u[j] >= u[i] + 1 - N * (1 - y[i, j]), name=f"mtz_{i}_{j}")

    # 3.6 硬约束：计算每个任务的最低安全高度
    min_height_for_task = {}
    for j in task_ids:
        task = task_list[j]
        min_h = task['tower_height']  # 至少要高于本任务电塔高度
        # 检查所有高压线的弧垂高度
        for i_p, j_p, sag_h in power_edges:
            min_h = max(min_h, sag_h)
        min_height_for_task[j] = min_h
    
    # 3.7 离散参数选择唯一性 + 高度硬约束
    for j in task_ids:
        model.addConstr(cp.quicksum(s[j, k] for k in range(len(speed_keys))) == 1, name=f"speed_unique_{j}")
        model.addConstr(cp.quicksum(h[j, m] for m in range(len(height_keys))) == 1, name=f"height_unique_{j}")
        # 高度硬约束：必须严格高于最低安全高度（不能等于或低于）
        for m, hm in enumerate(height_keys):
            height_val, _ = S_height[hm]  # S_height是(高度,功耗系数)
            if height_val <= min_height_for_task[j]:
                model.addConstr(h[(j, m)] == 0, name=f"height_hard_constr_{j}_{m}")

    # 3.8 预计算弧距离（基地->任务、任务->任务）
    arc_dist = {}
    for i, j in arcs:
        if i == depot:
            arc_dist[(i, j)] = calc_distance(takeoff_pos, task_list[j]['pos'])
        else:
            arc_dist[(i, j)] = calc_distance(task_list[i]['pos'], task_list[j]['pos'])

    # 3.9 耗时约束：总耗时<=关卡时间限制
    t_fly_expr = cp.LinExpr()  # 总飞行耗时
    y_s = {}
    for i, j in arcs:
        for k, sk in enumerate(speed_keys):
            v, _ = S_speed[sk]
            t_fly = arc_dist[(i, j)] / v if v > 0 else 0
            y_s[(i, j, k)] = model.addVar(vtype=COPT.BINARY, name=f"y_s_{i}_{j}_{k}")
            model.addConstr(y_s[(i, j, k)] <= y[(i, j)], name=f"y_s_con1_{i}_{j}_{k}")
            model.addConstr(y_s[(i, j, k)] <= s[(j, k)], name=f"y_s_con2_{i}_{j}_{k}")
            model.addConstr(y_s[(i, j, k)] >= y[(i, j)] + s[(j, k)] - 1, name=f"y_s_con3_{i}_{j}_{k}")
            t_fly_expr += y_s[(i, j, k)] * t_fly

    t_exec_total = sum(task['t_exec'] for task in task_list)  # 总任务执行耗时
    model.addConstr(t_total == t_fly_expr + t_exec_total, name="t_total_constr")
    model.addConstr(t_total <= fixed_params['t_max'], name="t_max_constr")

    # 3.10 电量约束：总电量消耗<=电池容量
    E_fly_expr = cp.LinExpr()  # 总飞行电量消耗
    E_exec_expr = cp.LinExpr()  # 总任务执行电量消耗
    for i, j in arcs:
        for k, sk in enumerate(speed_keys):
            v, pc = S_speed[sk]
            P_e = fixed_params['P_e_base'] * pc
            t_fly = arc_dist[(i, j)] / v if v > 0 else 0
            E_fly_expr += y_s[(i, j, k)] * (P_e * t_fly)
    P_exec = fixed_params.get('P_exec_base', fixed_params['P_e_base'])
    for j in task_ids:
        E_exec_expr += P_exec * task_list[j]['t_exec']
    model.addConstr(E_total_used == E_fly_expr + E_exec_expr, name="E_total_constr")
    model.addConstr(E_total_used <= fixed_params['Q'], name="E_max_constr")

    # 3.11 总S评分约束：最大化综合评分（考虑真实风险和动态风速）
    S_expr = cp.LinExpr()
    for i, j in arcs:
        task = task_list[j]
        # 获取路径起点
        start_pos = takeoff_pos if i == depot else task_list[i]['pos']
        end_pos = task_list[j]['pos']
        # 估算步骤索引（用于动态风速）
        estimated_step = j + 1
        # 计算动态风速
        if estimated_step > len(task_list) // 2:
            current_vw = 15.0
        else:
            current_vw = 8.0
        
        for k, sk in enumerate(speed_keys):
            for m, hm in enumerate(height_keys):
                # 预计算每条弧+参数组合的S值
                v, pc = S_speed[sk]
                h_val, hpc = S_height[hm]
                
                # 首先检查高度是否足够（避免无效计算）
                if h_val < min_height_for_task[j]:
                    continue
                
                P_e = fixed_params['P_e_base'] * pc * hpc  # 飞行功率 = 基础功率 * 速度系数 * 高度系数
                dist = arc_dist[(i, j)]
                t_fly = dist / v if v > 0 else 0
                E_fly = P_e * t_fly
                E_rem = fixed_params['Q'] - E_fly - P_exec * task['t_exec']
                E_used = 1 - (E_rem / fixed_params['Q']) if fixed_params['Q'] > 0 else 1
                t_ratio = (t_fly + task['t_exec']) / fixed_params['t_max'] if fixed_params['t_max'] > 0 else 1
                
                # 使用真实风险计算
                risk_val, collision = compute_segment_risk(start_pos, end_pos, h_val, task_list, power_edges)
                
                if collision:
                    # 如果发生碰撞，这个选项不允许选择
                    continue
                
                # 计算 t_risk（碰撞风险秒数）
                t_risk = risk_val * 3  # 风险值转换为碰撞风险秒数
                
                w_adj = adjust_weights(current_vw, E_used, t_ratio, fixed_params['w0'])
                eff = compute_efficiency(
                    t_fly + task['t_exec'],
                    fixed_params['t_max'],
                    1,
                    fixed_params['N_total'],
                    E_rem / P_exec if P_exec > 0 else 0
                )
                
                # 使用动态风速计算安全评分（和calc_task_S_game一致，乘以(1 - risk)）
                base_saf = compute_safety(
                    current_vw, E_used, h_val, min_height_for_task[j], task['d_zone'],
                    t_risk, fixed_params['wind_dir'],
                    fixed_params['k1'], fixed_params['k2'], fixed_params['k3'],
                    fixed_params['k4'], fixed_params['beta_buffer_ratio'], w_adj[1]
                )
                saf = max(0.0, base_saf * (1 - risk_val))
                
                res = compute_resilience(
                    E_rem / fixed_params['Q'] if fixed_params['Q'] > 0 else 0,
                    (fixed_params['t_max'] - t_fly - task['t_exec']) / fixed_params['t_max'] if fixed_params['t_max'] > 0 else 0
                )
                
                S_ijkm = w_adj[0] * eff + w_adj[1] * saf + w_adj[2] * res
                
                y_s_h = model.addVar(vtype=COPT.BINARY, name=f"y_s_h_{i}_{j}_{k}_{m}")
                model.addConstr(y_s_h <= y_s[(i, j, k)], name=f"y_s_h_con1_{i}_{j}_{k}_{m}")
                model.addConstr(y_s_h <= h[(j, m)], name=f"y_s_h_con2_{i}_{j}_{k}_{m}")
                model.addConstr(y_s_h >= y_s[(i, j, k)] + h[(j, m)] - 1, name=f"y_s_h_con3_{i}_{j}_{k}_{m}")
                S_expr += y_s_h * S_ijkm

    model.addConstr(S_total == S_expr, name="S_total_constr")

    # 4. 设置目标函数：最大化总S评分
    model.setObjective(S_total, COPT.MAXIMIZE)

    # 5. 求解模型
    model.solve()

    # 6. 解析最优解（游戏化输出）
    if model.status == COPT.OPTIMAL:
        # 提取最优路径：基地 -> 首任务 -> ... -> 末任务
        next_node = {}
        for i, j in arcs:
            if y[(i, j)].x > 0.9:
                next_node[i] = j

        route = []
        visited = set()
        cur = next_node.get(depot)
        while cur is not None and cur not in visited:
            route.append(cur)
            visited.add(cur)
            cur = next_node.get(cur)

        # 容错：若求解结果存在数值误差导致路径不完整，补齐剩余任务
        if len(route) < N:
            for j in task_ids:
                if j not in visited:
                    route.append(j)

        task_choice = {}
        for j in task_ids:
            opt_speed = speed_keys[0]
            for k, sk in enumerate(speed_keys):
                if s[(j, k)].x > 0.9:
                    opt_speed = sk
                    break
            opt_height = height_keys[0]
            for m, hm in enumerate(height_keys):
                if h[(j, m)].x > 0.9:
                    opt_height = hm
                    break
            task_choice[j] = (opt_speed, opt_height)

        opt_task_order = [task_list[j] for j in route]
        opt_discrete_choice = []
        for step_idx, task_idx in enumerate(route, start=1):
            opt_speed, opt_height = task_choice[task_idx]
            opt_discrete_choice.append({
                'step': step_idx,
                'speed_select': opt_speed,
                'height_select': opt_height
            })

        # 计算每步详细参数
        step_game_params = []
        prev_pos = takeoff_pos
        t_used_prev = 0
        E_rem_prev = fixed_params['Q']
        total_S = 0
        for idx, (task, choice) in enumerate(zip(opt_task_order, opt_discrete_choice)):
            s_res = calc_task_S_game(discrete_params, fixed_params, task, prev_pos,
                                     t_used_prev, E_rem_prev,
                                     choice['speed_select'], choice['height_select'],
                                     task_list, power_edges, idx + 1, N)
            total_S += s_res['S']
            step_game_params.append({
                'step': idx + 1,
                'task_id': task['id'],
                'task_pos': task['pos'],
                'prev_pos': prev_pos,
                **s_res
            })
            # 更新状态
            prev_pos = task['pos']
            t_used_prev = s_res['t_total']
            E_rem_prev = s_res['E_rem']
        # 整理结果
        return {
            'solve_status': '游戏化最优解',
            'total_S': round(total_S, 4),
            'total_t': round(t_used_prev, 2),
            'total_E_used': round(fixed_params['Q'] - E_rem_prev, 2),
            'opt_task_order': [task['id'] for task in opt_task_order],
            'opt_discrete_choice': opt_discrete_choice,
            'step_game_params': step_game_params
        }
    else:
        return {
            'solve_status': f'求解失败（状态码：{model.status}）',
            'total_S': 0,
            'opt_task_order': [],
            'opt_discrete_choice': [],
            'step_game_params': []
        }


def print_game_result(result):
    """
    游戏化结果打印（适配玩家视角，中文展示）
    返回：可直接对接前端的DataFrame
    """
    print("="*100)
    print("📱 无人机巡检游戏 - 全局最优操作推荐")
    print("="*100)
    print(f"求解状态：{result['solve_status']}")
    print(f"🎯 总综合评分：{result['total_S']}（越高越优）")
    print(f"⏱ 总耗时：{result['total_t']} 秒（剩余时间：{fixed_params['t_max'] - result['total_t']} 秒）")
    print(f"🔋 总电量消耗：{result['total_E_used']} 焦耳（剩余电量：{fixed_params['Q'] - result['total_E_used']} 焦耳）")
    print(f"📝 最优任务顺序：{result['opt_task_order']}")
    print("\n🎮 每步最优操作推荐+详细参数（游戏内按步骤展示）")
    print("-"*100)
    # 整理成玩家易理解的DataFrame
    df = pd.DataFrame(result['step_game_params'])
    core_cols = [
        'step', 'task_id', 'speed_select', 'height_select', 'S',
        'eff', 'saf', 'res', 'dist', 'v_fly', 'h',
        't_fly', 't_total', 'E_rem', 'E_used'
    ]
    df_rename = df[core_cols].rename(columns={
        'step': '步骤',
        'task_id': '当前任务',
        'speed_select': '推荐速度档',
        'height_select': '推荐高度档',
        'S': '本步评分',
        'eff': '效率分',
        'saf': '安全分',
        'res': '弹性分',
        'dist': '飞行距离(m)',
        'v_fly': '实际速度(m/s)',
        'h': '实际高度(m)',
        't_fly': '飞行耗时(s)',
        't_total': '累计耗时(s)',
        'E_rem': '剩余电量(J)',
        'E_used': '电量使用比例'
    })
    print(df_rename.round(4))
    # 保存结果
    df_rename.to_excel("无人机巡检游戏_最优操作记录.xlsx", index=False)
    print("\n💾 操作记录已保存为：无人机巡检游戏_最优操作记录.xlsx")
    return df_rename

if __name__ == "__main__":
    print("✅ 游戏化参数初始化完成")
    print("\n📌 玩家可操作参数：")
    for param_type, options in discrete_params.items():
        print(f"  {param_type}：{options}")
    print("\n📌 后台核心参数（PPT目标函数）：")
    print(f"  总任务数：{fixed_params['N_total']} 个")
    print(f"  初始权重（效率/安全/弹性）：{fixed_params['w0']}")
    print(f"  电池总容量：{fixed_params['Q']} 焦耳")

    print("✅ 初级关卡任务生成完成（固定任务版）")
    print("\n📌 任务列表详情：")
    for task in task_list:
        print(
            f"  {task['id']}：坐标{task['pos']}，基础高度{task['h_req_base']}米，"
            f"执行时间{task['t_exec']}秒，管制区距离{task['d_zone']}米"
        )

    test_task = task_list[0]
    test_S = calc_task_S_game(
        discrete_params, fixed_params, test_task, (0, 0), 0, fixed_params['Q'], '中速', '安全档'
    )
    print("✅ 单任务S值计算完成")
    print(f"\n📌 测试任务：{test_task['id']}")
    print(f"  玩家选择：速度={test_S['speed_select']}，高度={test_S['height_select']}")
    print(f"  综合评分S：{test_S['S']}")
    print(f"  三项子评分：效率={test_S['eff']}，安全={test_S['saf']}，弹性={test_S['res']}")
    print(f"  关键参数：飞行距离{test_S['dist']}米，剩余电量{test_S['E_rem']}焦耳")

    game_result = solve_opt_task_order_game(discrete_params, fixed_params, task_list)
    print(f"✅ COPT求解完成：{game_result['solve_status']}")
    if game_result['solve_status'] == '游戏化最优解':
        print(f"\n📌 全局最优结果：")
        print(f"  总综合评分：{game_result['total_S']}")
        print(f"  最优任务顺序：{game_result['opt_task_order']}")
        print(f"  总耗时：{game_result['total_t']} 秒，剩余时间：{fixed_params['t_max'] - game_result['total_t']} 秒")
        print(
            f"  总电量消耗：{game_result['total_E_used']} 焦耳，剩余电量：{fixed_params['Q'] - game_result['total_E_used']} 焦耳"
        )
        print_game_result(game_result)
    else:
        print(f"❌ 求解失败：{game_result['solve_status']}")
