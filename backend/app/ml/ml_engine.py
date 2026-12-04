"""
ML Intelligence Engine for CampaignIQ
Integrates the preserved trained XGBoost models and preprocessors directly
from model_loader.py without modifying or retraining the .pkl artifacts.
"""

import logging
import math
import numpy as np
import pandas as pd

pd.set_option("future.no_silent_downcasting", True)

from .model_loader import (
    original_model,
    original_preprocessor,
    v2_model,
    v2_preprocessor,
)

logger = logging.getLogger(__name__)

# Feature definitions matching model training exactly (duration strictly omitted)
OPTIONAL_FEATURES = [
    "contact", "month", "day_of_week", "campaign",
    "pdays", "previous", "poutcome",
    "emp.var.rate", "cons.price.idx", "cons.conf.idx",
    "euribor3m", "nr.employed",
    "was_previously_contacted",
    "had_previous_campaign",
]

FEATURES = [
    "age", "job", "marital", "education", "default",
    "housing", "loan", "contact", "month", "day_of_week",
    "campaign", "pdays", "previous", "poutcome",
    "emp.var.rate", "cons.price.idx", "cons.conf.idx",
    "euribor3m", "nr.employed",
    "was_previously_contacted",
    "had_previous_campaign",
]

NUMERIC_FEATURES = [
    "age", "campaign", "pdays", "previous",
    "emp.var.rate", "cons.price.idx", "cons.conf.idx",
    "euribor3m", "nr.employed",
    "was_previously_contacted",
    "had_previous_campaign",
]

VALIDATION_THRESHOLDS = {
    "Original XGBoost": {
        "Complete": 0.73046,
        "10% missing": 0.55532,
        "25% missing": 0.55385,
    },
    "Missingness-Aware V2": {
        "40% missing": 0.66003,
        "60% missing": 0.58101,
        "100% missing": 0.49670,
    },
}


def prepare_customer_data(raw_records):
    """
    Transforms raw customer dictionary or list of dictionaries into a DataFrame
    ready for feature extraction and model inference.
    """
    if isinstance(raw_records, dict):
        raw_records = [raw_records]

    df = pd.DataFrame(raw_records)

    rename_mapping = {
        "emp_var_rate": "emp.var.rate",
        "cons_price_idx": "cons.price.idx",
        "cons_conf_idx": "cons.conf.idx",
        "nr_employed": "nr.employed",
    }
    df = df.rename(columns=rename_mapping)
    df = df.replace({None: np.nan, "": np.nan}).infer_objects(copy=False)

    for col in FEATURES:
        if col not in df.columns:
            df[col] = np.nan

    if "pdays" in df.columns:
        df["was_previously_contacted"] = np.where(
            df["pdays"].isna(),
            np.nan,
            (df["pdays"] != 999).astype(float),
        )
    else:
        df["was_previously_contacted"] = np.nan

    if "previous" in df.columns:
        df["had_previous_campaign"] = np.where(
            df["previous"].isna(),
            np.nan,
            (df["previous"] > 0).astype(float),
        )
    else:
        df["had_previous_campaign"] = np.nan

    df = df[FEATURES].copy()

    for col in NUMERIC_FEATURES:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    return df


def choose_model(row_series):
    """
    Selects the best model and validation threshold for a single record
    based on missing optional fields count.
    """
    missing_count = int(row_series[OPTIONAL_FEATURES].isna().sum())
    total_optional = len(OPTIONAL_FEATURES)
    missing_pct = (missing_count / total_optional) * 100.0

    if missing_count <= 3:
        model = original_model
        preprocessor = original_preprocessor
        model_name = "Original XGBoost"

        if missing_count == 0:
            scenario = "Complete"
            threshold = VALIDATION_THRESHOLDS[model_name]["Complete"]
        elif missing_count == 1:
            scenario = "10% missing"
            threshold = VALIDATION_THRESHOLDS[model_name]["10% missing"]
        else:
            scenario = "25% missing"
            threshold = VALIDATION_THRESHOLDS[model_name]["25% missing"]
    else:
        model = v2_model
        preprocessor = v2_preprocessor
        model_name = "Missingness-Aware V2"

        if missing_count <= 7:
            scenario = "40% missing"
            threshold = VALIDATION_THRESHOLDS[model_name]["40% missing"]
        elif missing_count <= 11:
            scenario = "60% missing"
            threshold = VALIDATION_THRESHOLDS[model_name]["60% missing"]
        else:
            scenario = "100% missing"
            threshold = VALIDATION_THRESHOLDS[model_name]["100% missing"]

    return {
        "model": model,
        "preprocessor": preprocessor,
        "model_name": model_name,
        "scenario": scenario,
        "threshold": threshold,
        "missing_count": missing_count,
        "missing_percentage": round(missing_pct, 2),
    }


def determine_priority(probability, threshold=None):
    """
    Categorizes customers into operational priority tiers for call center queues.
    - High: >= 60% (>= 0.60)
    - Medium: >= 30% and < 60% (>= 0.30 and < 0.60)
    - Low: < 30% (< 0.30)
    """
    if probability >= 0.60:
        return "High"
    elif probability >= 0.30:
        return "Medium"
    else:
        return "Low"


def predict_single(customer_dict):
    """
    Runs end-to-end prediction for a single customer dictionary.
    Returns scoring dictionary with probability, priority, and metadata.
    """
    data = prepare_customer_data(customer_dict)
    selection = choose_model(data.iloc[0])

    model = selection["model"]
    preprocessor = selection["preprocessor"]

    if model is None or preprocessor is None:
        raise RuntimeError(f"ML model or preprocessor for {selection['model_name']} is not loaded.")

    processed = preprocessor.transform(data)
    probability = float(model.predict_proba(processed)[0][1])
    if not math.isfinite(probability) or probability < 0.0 or probability > 1.0:
        raise RuntimeError(f"Model produced invalid probability value: {probability}")

    threshold = selection["threshold"]
    prediction = int(probability >= threshold)
    priority = determine_priority(probability, threshold)

    return {
        "selected_model": selection["model_name"],
        "scenario": selection["scenario"],
        "missing_features_count": selection["missing_count"],
        "missing_percentage": selection["missing_percentage"],
        "subscription_probability": round(probability, 4),
        "subscription_percentage": round(probability * 100, 2),
        "predicted_outcome": prediction,
        "priority": priority,
        "validation_threshold": threshold,
    }


def batch_score_customers(customer_records, campaign_id=None, return_failures=False):
    """
    Batches scoring across multiple customer database records using vectorized
    chunked inference grouped by missingness-aware model route, with safe
    per-row fallback so individual malformed records never abort a batch.
    """
    if not customer_records:
        return ([], []) if return_failures else []

    records_data = []
    customer_ids = []
    for c in customer_records:
        c_dict = c.to_dict() if hasattr(c, "to_dict") else dict(c)
        customer_ids.append(c_dict["id"])
        records_data.append(c_dict)

    df_prepared = prepare_customer_data(records_data)
    results = []
    failures = []

    groups = {}
    selections_by_idx = {}
    for idx, row in df_prepared.iterrows():
        selection = choose_model(row)
        selections_by_idx[idx] = selection
        key = (selection["model_name"], selection["scenario"])
        groups.setdefault(key, []).append(idx)

    def _build_pred_record(cust_id, selection, prob):
        if not math.isfinite(prob) or prob < 0.0 or prob > 1.0:
            raise RuntimeError(f"Model produced invalid probability value: {prob}")
        threshold = selection["threshold"]
        outcome = int(prob >= threshold)
        priority = determine_priority(prob, threshold)
        return {
            "customer_id": cust_id,
            "campaign_id": campaign_id,
            "model_used": selection["model_name"],
            "scenario": selection["scenario"],
            "subscription_probability": round(prob, 4),
            "priority": priority,
            "predicted_outcome": outcome,
            "missing_features_count": selection["missing_count"],
        }

    chunk_size = 100
    for _, idx_list in groups.items():
        first_sel = selections_by_idx[idx_list[0]]
        model = first_sel["model"]
        preprocessor = first_sel["preprocessor"]

        for start in range(0, len(idx_list), chunk_size):
            chunk_indices = idx_list[start:start + chunk_size]
            chunk_df = df_prepared.loc[chunk_indices]

            try:
                if model is None or preprocessor is None:
                    raise RuntimeError(f"ML model or preprocessor for {first_sel['model_name']} is not loaded.")
                processed = preprocessor.transform(chunk_df)
                probs = model.predict_proba(processed)[:, 1]
                for row_idx, prob in zip(chunk_indices, probs):
                    cust_id = customer_ids[row_idx]
                    sel = selections_by_idx[row_idx]
                    results.append(_build_pred_record(cust_id, sel, float(prob)))
            except Exception:
                for row_idx in chunk_indices:
                    cust_id = customer_ids[row_idx]
                    sel = selections_by_idx[row_idx]
                    try:
                        if sel["model"] is None or sel["preprocessor"] is None:
                            raise RuntimeError(f"ML model or preprocessor for {sel['model_name']} is not loaded.")
                        row_df = df_prepared.loc[[row_idx]]
                        processed = sel["preprocessor"].transform(row_df)
                        prob = float(sel["model"].predict_proba(processed)[0][1])
                        results.append(_build_pred_record(cust_id, sel, prob))
                    except Exception as err:
                        logger.warning("Failed to score customer ID %s: %s", cust_id, err)
                        failures.append({"customer_id": cust_id, "error": str(err)})

    priority_order = {"High": 1, "Medium": 2, "Low": 3}
    results.sort(
        key=lambda r: (priority_order.get(r["priority"], 99), -r["subscription_probability"])
    )

    if return_failures:
        return results, failures
    return results
