
import main
import random

random.seed(42)

print("Testing generate_game_scenario...")

for i in range(5):
    print(f"\n=== Test {i+1} ===")
    tasks, power_edges, blocked_arc, no_fly_polygon = main.generate_game_scenario(n_tasks=6, max_attempts=15)
    
    print(f"Generated {len(tasks)} tasks")
    print(f"Power edges: {power_edges}")
    print(f"Blocked arc: {blocked_arc}")
    print(f"No fly polygon: {no_fly_polygon}")
    
    if no_fly_polygon:
        points = [t['pos'] for t in tasks]
        if blocked_arc:
            i, j = blocked_arc
            if i == -1:
                p1 = (0, 0)
                p2 = points[j]
            elif j == -1:
                p1 = points[i]
                p2 = (0, 0)
            else:
                p1 = points[i]
                p2 = points[j]
            
            cx = (p1[0] + p2[0]) / 2
            cy = (p1[1] + p2[1]) / 2
            
            # 计算多边形中心点
            poly_cx = sum(p[0] for p in no_fly_polygon) / len(no_fly_polygon)
            poly_cy = sum(p[1] for p in no_fly_polygon) / len(no_fly_polygon)
            
            print(f"Blocked between: {p1} and {p2}")
            print(f"Midpoint: ({cx:.1f}, {cy:.1f})")
            print(f"Polygon center: ({poly_cx:.1f}, {poly_cy:.1f})")
            
            # 计算多边形尺寸
            xs = [p[0] for p in no_fly_polygon]
            ys = [p[1] for p in no_fly_polygon]
            width = max(xs) - min(xs)
            height = max(ys) - min(ys)
            print(f"Polygon size: width={width:.1f}, height={height:.1f}")
            
            # 计算两点之间的距离
            dist = ((p1[0]-p2[0])**2 + (p1[1]-p2[1])**2)**0.5
            print(f"Distance between points: {dist:.1f}")
            print(f"Polygon size ratio: {width/dist:.2f}x{height/dist:.2f}")
