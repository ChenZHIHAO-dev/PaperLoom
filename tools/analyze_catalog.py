"""Preview or explicitly requeue one paper's failed public analysis; no model call here."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.analysis.automatic import main


if __name__ == '__main__':
    main()
