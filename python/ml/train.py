"""Train the soil moisture forecaster: python -m ml.train"""

import json
import os

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import LinearRegression

from twin.weather import WeatherSeries

from .data import FEATURES, examples, simulate_season

CONFIG = json.load(open(os.environ.get("CONFIG_PATH", "/config/greenhouse.json")))
MODEL_PATH = os.environ.get("MODEL_PATH", "/models/soil.joblib")
CACHE = os.environ.get("CACHE_DIR", "/cache")
TRAIN_YEARS, TEST_YEAR = (2022, 2023, 2024), 2025


def season(year: int) -> WeatherSeries:
    return WeatherSeries.load(CONFIG["site"], f"{year}-04-01", f"{year}-09-30", CACHE)


def dataset(years) -> tuple:
    parts = []
    for year in years:
        weather = season(year)
        for index, crop in enumerate(CONFIG["crops"].values()):
            parts.append(
                examples(
                    weather, simulate_season(weather, crop, seed=year * 10 + index)
                )
            )
    return tuple(np.concatenate(column) for column in zip(*parts))


def main() -> None:
    x_train, y_train, _ = dataset(TRAIN_YEARS)
    x_test, y_test, hours = dataset([TEST_YEAR])
    print(f"{len(y_train)} training rows, {len(y_test)} test rows")

    linear = LinearRegression().fit(x_train, y_train)
    boosted = HistGradientBoostingRegressor(
        max_iter=300, learning_rate=0.08, random_state=0
    ).fit(x_train, y_train)

    predictions = {
        "persistence": np.zeros_like(y_test),
        "linear regression": linear.predict(x_test),
        "gradient boosting": boosted.predict(x_test),
    }
    print(f"\nMean absolute error on {TEST_YEAR}, in % VWC")
    print(f"{'model':<20}" + "".join(f"{f'+{h} h':>8}" for h in (1, 3, 6)))
    for name, predicted in predictions.items():
        errors = [np.abs(predicted - y_test)[hours == h].mean() for h in (1, 3, 6)]
        print(f"{name:<20}" + "".join(f"{error:8.2f}" for error in errors))

    os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)
    joblib.dump({"model": boosted, "features": FEATURES}, MODEL_PATH)
    print(f"\nSaved {MODEL_PATH}")


if __name__ == "__main__":
    main()
