#!/usr/bin/env python3
from pathlib import Path
import runpy
runpy.run_path(str(Path(__file__).with_name("llama_chat+display+train_b-m-e.py")), run_name="__main__")
