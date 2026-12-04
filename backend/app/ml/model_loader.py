"""Loads the preserved trained XGBoost models and preprocessing artifacts."""

from pathlib import Path
import joblib

# Artifacts live in backend/ (two levels above backend/app/ml/)
MODEL_DIR = Path(__file__).resolve().parents[2]

ORIGINAL_MODEL_PATH = MODEL_DIR / "campaigniq_xgboost.pkl"
ORIGINAL_PREPROCESSOR_PATH = MODEL_DIR / "campaigniq_xgboost_preprocessor.pkl"

V2_MODEL_PATH = MODEL_DIR / "campaigniq_xgboost_v2.pkl"
V2_PREPROCESSOR_PATH = MODEL_DIR / "campaigniq_xgboost_v2_preprocessor.pkl"


def load_artifact(path: Path):
    """Loads a serialized joblib artifact from disk, raising FileNotFoundError if absent."""
    if not path.exists():
        raise FileNotFoundError(f"Model artifact not found: {path}")
    return joblib.load(path)


original_model = load_artifact(ORIGINAL_MODEL_PATH)
original_preprocessor = load_artifact(ORIGINAL_PREPROCESSOR_PATH)

v2_model = load_artifact(V2_MODEL_PATH)
v2_preprocessor = load_artifact(V2_PREPROCESSOR_PATH)
