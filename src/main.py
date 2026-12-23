"""Symlink Creator entry point.

Normal start  -> opens the GUI.
``--job ...`` -> headless helper used for the UAC-elevated re-run of one operation.
"""
import sys


def main() -> int:
    if "--job" in sys.argv:
        from core import job_main
        return job_main(sys.argv[1:])
    from gui import run
    run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
