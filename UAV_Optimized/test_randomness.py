
import main
import random

print("Testing generate_game_scenario randomness...")
print()

# 确保每次都有随机种子
random.seed()

for i in range(5):
    print(f"=== Test {i+1} ===")
    tasks, power_edges, blocked_arc, no_fly_polygon = main.generate_game_scenario(n_tasks=6, max_attempts=15)
    
    print(f"Blocked arc: {blocked_arc}")
    print(f"Task positions:")
    for j, t in enumerate(tasks):
        print(f"  任务{j+1}: {t['pos']}")
    
    if no_fly_polygon:
        print(f"No-fly polygon center: ({sum(p[0] for p in no_fly_polygon)/6:.1f}, {sum(p[1] for p in no_fly_polygon)/6:.1f})")
    
    print()
