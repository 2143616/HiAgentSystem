import os, sys
current_dir = os.path.abspath(__file__)
src_path = os.path.dirname(current_dir)
sys.path.insert(0, src_path)
from . import result_generate
from . import test_generate_stytem
