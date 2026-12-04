"""Machine Learning Single-Customer Prediction Router."""

from fastapi import APIRouter, Depends

from ..ml.ml_engine import predict_single
from ..models import User
from ..schemas.prediction import PredictSingleRequest, PredictSingleResponse
from ..utils.errors import APIError
from ..utils.security import require_authenticated

router = APIRouter(tags=["Machine Learning / Prediction APIs"])


@router.post(
    "/api/predict/single",
    response_model=PredictSingleResponse,
    summary="Score a single customer using preserved XGBoost models",
)
def api_predict_single(
    payload: PredictSingleRequest,
    current_user: User = Depends(require_authenticated),
):
    """Scores a single customer JSON without creating a campaign."""
    try:
        result = predict_single(payload.model_dump())
        return {"status": "success", "prediction": result}
    except RuntimeError as exc:
        raise APIError(str(exc), status_code=503)
    except Exception as exc:
        raise APIError(str(exc), status_code=400)
