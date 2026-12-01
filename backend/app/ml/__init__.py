"""ML model loading and scoring package for CampaignIQ."""

from .ml_engine import (
    FEATURES,
    NUMERIC_FEATURES,
    OPTIONAL_FEATURES,
    VALIDATION_THRESHOLDS,
    batch_score_customers,
    choose_model,
    determine_priority,
    predict_single,
    prepare_customer_data,
)
from .model_loader import (
    ORIGINAL_MODEL_PATH,
    ORIGINAL_PREPROCESSOR_PATH,
    V2_MODEL_PATH,
    V2_PREPROCESSOR_PATH,
    load_artifact,
    original_model,
    original_preprocessor,
    v2_model,
    v2_preprocessor,
)

__all__ = [
    "ORIGINAL_MODEL_PATH",
    "ORIGINAL_PREPROCESSOR_PATH",
    "V2_MODEL_PATH",
    "V2_PREPROCESSOR_PATH",
    "load_artifact",
    "original_model",
    "original_preprocessor",
    "v2_model",
    "v2_preprocessor",
    "OPTIONAL_FEATURES",
    "FEATURES",
    "NUMERIC_FEATURES",
    "VALIDATION_THRESHOLDS",
    "prepare_customer_data",
    "choose_model",
    "determine_priority",
    "predict_single",
    "batch_score_customers",
]
