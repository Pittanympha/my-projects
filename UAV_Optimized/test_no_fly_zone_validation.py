import sys
sys.path.insert(0, 'd:\\dda4080\\UAV_Optimized (2)(1)\\UAV_Optimized')
import main
import random

def test_validation():
    print("=== Testing No-Fly Zone Validation ===")
    failed = 0
    passed = 0
    
    for i in range(20):
        print(f"\nTest {i+1}/20:")
        task_list, power_edges, blocked_arc, no_fly_polygon = main.generate_game_scenario(n_tasks=6, max_attempts=10)
        
        if no_fly_polygon is None:
            print("  -> No No-Fly Zone")
            passed += 1
            continue
        
        points = [t['pos'] for t in task_list]
        
        # Check if validate_no_fly_zone returns True
        valid = main.validate_no_fly_zone(points, power_edges, blocked_arc, no_fly_polygon, margin_factor=1.5)
        
        if valid:
            print(f"  [PASS] No-Fly Zone is valid!")
            print(f"  -> Blocked Arc: {blocked_arc}")
            passed += 1
        else:
            print(f"  [FAIL] No-Fly Zone is invalid!")
            failed += 1
    
    print(f"\n=== Test Results ===")
    print(f"Passed: {passed}/{failed + passed}")
    print(f"Failed: {failed}/{failed + passed}")
    
    return failed == 0

if __name__ == "__main__":
    success = test_validation()
    if success:
        print("\n[SUCCESS] All tests passed!")
        sys.exit(0)
    else:
        print("\n[FAILURE] Some tests failed!")
        sys.exit(1)
