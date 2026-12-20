"""Test settings must exist before app.main reads the environment."""
import os
import sys

os.environ["APP_ENV"] = "test"
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["API_TOKEN"] = "test-token"
os.environ["MAX_TASKS"] = "5"

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
