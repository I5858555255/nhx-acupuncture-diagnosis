"""pytest 根配置：确保 src/nhx 可导入。"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))
