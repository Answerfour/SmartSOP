"""
AI Engine Configuration
───────────────────────
Centralized default paths and parameters for all perception modules.
Model paths, ROI defaults, detection thresholds, etc.
"""

from pathlib import Path

# ── Project Root ──────────────────────────────────────────────────────────────
# config.py is at ai-engine/config.py, so parent.parent = project root
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# ── Model Paths ───────────────────────────────────────────────────────────────
_MODELS_DIR = PROJECT_ROOT / "models"
DEFAULT_ROD_MODEL = str(_MODELS_DIR / "detection" / "yolo12s-rod.pt")
DEFAULT_SAFETY_MODEL = str(_MODELS_DIR / "detection" / "yolo12s-safety.pt")
DEFAULT_SOP_MODEL = str(_MODELS_DIR / "detection" / "yolo12s-sop.pt")
DEFAULT_POSE_MODEL_DIR = _MODELS_DIR / "pose"

# ── Detection ─────────────────────────────────────────────────────────────────
DEFAULT_CONF_THRESHOLD = 0.3
DEFAULT_SAFETY_CONF_THRESHOLD = 0.4
DEFAULT_SOP_CONF_THRESHOLD = 0.3

# ── Hand-Object Interaction ──────────────────────────────────────────────────
HAND_INTERACTION_DIST_THRESH = 50.0  # pixels

# ── ROI ───────────────────────────────────────────────────────────────────────
DEFAULT_ROI = (556, 355, 1635, 1119)  # (x, y, w, h)

# ── Tracking ──────────────────────────────────────────────────────────────────
DEFAULT_TRACK_BUFFER = 30
DEFAULT_TRACK_THRESH = 0.3

# ── Pose ──────────────────────────────────────────────────────────────────────
PERSON_EXPAND_RATIO = 3.0  # Expand rod bbox to cover person for RTMPose

# ── PPE Class Names ──────────────────────────────────────────────────────────
PPE_NAMES = {
    0: "safety_hat",
    1: "work_clothes",
    2: "safety_shoes",
    3: "glove",
}
