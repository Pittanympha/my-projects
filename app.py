from flask import Flask, render_template, jsonify, request
import main
from threading import Lock

app = Flask(__name__)

# 全局初始化游戏数据（线性6个任务）
discrete_params, fixed_params = main.init_game_params()

def build_feasible_tasks(
    n_tasks=6,
    takeoff_pos=(0, 0),
    init_range=(1000, 1000),
    max_attempts=100,
    shrink_ratio=0.8,
):
    """
    通过"生成-校验-重采样"确保任务集在COPT模型下可行。
    返回：(任务列表, 高压线列表, 阻断边, 禁飞区多边形, 对应最优解)。
    """
    x_span, y_span = init_range
    last_tasks = []
    for _ in range(max_attempts):
        # 使用新的场景生成函数
        candidate_tasks, power_edges, blocked_arc, no_fly_polygon = main.generate_game_scenario(n_tasks, max_attempts=10)
        result = main.solve_opt_task_order_game(discrete_params, fixed_params, candidate_tasks, takeoff_pos=takeoff_pos, power_edges=power_edges, blocked_arc=blocked_arc)
        if result.get('solve_status') == '游戏化最优解':
            return candidate_tasks, power_edges, blocked_arc, no_fly_polygon, result
        last_tasks = candidate_tasks
        x_span = max(60, int(x_span * shrink_ratio))
        y_span = max(60, int(y_span * shrink_ratio))
    # 最后尝试一次
    candidate_tasks, power_edges, blocked_arc, no_fly_polygon = main.generate_game_scenario(n_tasks, max_attempts=10)
    result = main.solve_opt_task_order_game(discrete_params, fixed_params, candidate_tasks, takeoff_pos=takeoff_pos, power_edges=power_edges, blocked_arc=blocked_arc)
    if result.get('solve_status') == '游戏化最优解':
        return candidate_tasks, power_edges, blocked_arc, no_fly_polygon, result
    return candidate_tasks, power_edges, blocked_arc, no_fly_polygon, None


# 随机生成6个任务（以基地(0,0)为中心分布，确保可行）
task_list, power_edges, blocked_arc, no_fly_polygon, initial_optimal_result = build_feasible_tasks(n_tasks=6, takeoff_pos=(0, 0), init_range=(1000, 1000))

# COPT最优解缓存（任务集生成阶段已完成求解，不再后台二次求解）
optimal_cache = {
    'status': 'ready' if initial_optimal_result else 'error',
    'result': initial_optimal_result,
    'error': None if initial_optimal_result else '任务集可行性生成失败，未获得最优解'
}
optimal_lock = Lock()


# 首页路由
@app.route('/')
def index():
    return render_template(
        'index.html',
        tasks=task_list,
        discrete=discrete_params,
        fixed=fixed_params,
        power_edges=power_edges,
        blocked_arc=blocked_arc,
        no_fly_polygon=no_fly_polygon
    )

# 计算单任务得分接口
@app.route('/calc-score', methods=['POST'])
def calc_score():
    data = request.json
    task_id = data['task_id']
    speed = data['speed']
    height = data['height']
    used_time = data['used_time']
    used_power = data['used_power']
    prev_pos = tuple(data.get('prev_pos', (0, 0)))
    step_idx = data.get('step_idx', 1)
    
    # 匹配任务
    task = next(t for t in task_list if t['id'] == task_id)
    # 调用main.py核心评分函数
    score_res = main.calc_task_S_game(
        discrete_params, fixed_params, task, prev_pos,
        used_time, fixed_params['Q'] - used_power,
        speed, height, task_list, power_edges, step_idx, len(task_list)
    )
    return jsonify(score_res)

# 重新生成场景接口
@app.route('/new-scene', methods=['GET'])
def new_scene():
    global task_list, power_edges, blocked_arc, no_fly_polygon, optimal_cache
    
    # 重新生成可行场景（包括COPT求解）
    task_list, power_edges, blocked_arc, no_fly_polygon, new_optimal_result = build_feasible_tasks(n_tasks=6, takeoff_pos=(0, 0), init_range=(1000, 1000))
    
    # 更新 COPT 缓存
    with optimal_lock:
        optimal_cache = {
            'status': 'ready' if new_optimal_result else 'error',
            'result': new_optimal_result,
            'error': None if new_optimal_result else '任务集可行性生成失败，未获得最优解'
        }
    
    # 准备返回数据
    tasks_data = []
    for t in task_list:
        tasks_data.append({
            'id': t['id'],
            'pos': t['pos'],
            'tower_height': t.get('tower_height', 20),
            't_exec': t.get('t_exec', 0)
        })
    power_lines_data = []
    for i, j, sag in power_edges:
        power_lines_data.append({
            'start': task_list[i]['pos'],
            'end': task_list[j]['pos'],
            'sag': sag
        })
    return jsonify({
        'tasks': tasks_data,
        'power_lines': power_lines_data,
        'blocked_arc': blocked_arc,
        'no_fly_polygon': no_fly_polygon
    })

# 获取COPT最优解接口
@app.route('/get-optimal', methods=['GET'])
def get_optimal():
    with optimal_lock:
        status = optimal_cache['status']
        if status == 'ready':
            return jsonify({
                'status': 'ready',
                'data': optimal_cache['result']
            })
        if status == 'error':
            return jsonify({
                'status': 'error',
                'message': optimal_cache['error']
            }), 500
    return jsonify({'status': 'pending'})

if __name__ == '__main__':
    app.run(debug=False, host='127.0.0.1', port=5000)
