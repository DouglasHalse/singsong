"""Run SingSong's neural karaoke feature from its own environment (`uv run python run.py`)."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = next(
    (
        candidate
        for candidate in (HERE, HERE.parent)
        if (candidate / "singsong" / "neural_karaoke.py").is_file()
    ),
    None,
)
if ROOT is None:
    raise SystemExit("neural_karaoke: cannot find the singsong package next to run.py")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from singsong.neural_karaoke import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
