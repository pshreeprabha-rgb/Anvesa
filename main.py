"""ARRRO main entry point."""

from runpy import run_module

if __name__ == "__main__":
    run_module("src.evaluation.run_experiment", run_name="__main__")
