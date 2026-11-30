"""Session defaults shared by the app and the bench.

The simulator scores when the ball crosses y = 46: that strip is the goal.
Bull's numbers are the reference kit the simulator is tuned against.
"""

ARENA = {"enemy_goal": (540, 0, 740, 46),
         "own_goal": (540, 674, 740, 720),
         "enemy_goal_center": (640.0, 23.0)}

BULL = {"safe_range": 210, "attack_range": 341, "super_range": 704,
        "super_type": "charge", "attack_projectile_radius": 0}
