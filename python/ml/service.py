"""HTTP API around the trained model: uvicorn ml.service:app"""

import os
from typing import Annotated

import joblib
from fastapi import FastAPI
from pydantic import BaseModel, Field

from .data import FEATURES, HORIZON_H, features

bundle = joblib.load(os.environ.get("MODEL_PATH", "/models/soil.joblib"))
if bundle["features"] != FEATURES:
    raise RuntimeError(
        "The model was trained on different features. Run ml.train again."
    )
model = bundle["model"]

app = FastAPI(title="Soil moisture forecaster")

SixHours = Annotated[list[float], Field(min_length=HORIZON_H, max_length=HORIZON_H)]


class Situation(BaseModel):
    vwc: float = Field(ge=0, le=100)
    kc: float = Field(gt=0, le=2)
    hour: float = Field(ge=0, le=24)
    temp: SixHours
    radiation: SixHours


class Forecast(BaseModel):
    vwc: list[float]


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/forecast")
def forecast(now: Situation) -> Forecast:
    """Soil moisture for each of the next six hours if nobody irrigates."""
    rows = features(now.vwc, now.kc, now.hour, now.temp, now.radiation)
    change = model.predict(rows)
    return Forecast(vwc=[round(max(0.0, now.vwc + c), 2) for c in change])
