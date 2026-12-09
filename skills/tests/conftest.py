"""Make the skills package importable without a colcon build."""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
# arm_skills.py uses the arm model from hardware_api (a sibling package).
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', 'hardware_api')))
