#!/usr/bin/env python3
from pathlib import Path
import runpy
runpy.run_path(str(Path(__file__).with_name("GPT21_chat+interact+train_m_K_e.py")), run_name="__main__")
