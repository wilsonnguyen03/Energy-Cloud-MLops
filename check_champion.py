import os

import mlflow
from dotenv import load_dotenv
from mlflow import MlflowClient

load_dotenv()
mlflow.set_tracking_uri(
    os.getenv("DATABASE_URL").replace("postgresql://", "postgresql+psycopg2://", 1)
)

c = MlflowClient()
print(c.get_registered_model("energy-price-forecaster").aliases)