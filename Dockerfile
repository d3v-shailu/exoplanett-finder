FROM python:3.12-slim

WORKDIR /app

# Install dependencies first so Docker layer caching works.
# (+cpu torch wheels live on the PyTorch index, not PyPI.)
COPY requirements.txt .
RUN pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt

# Ship only what the API + dashboard need: source, config, pinned registry,
# test predictions/features, phase-view cache, and figures.
COPY src/ src/
COPY config.yaml .
COPY models/registry/ models/registry/
COPY data/processed/features/test.csv data/processed/features/test.csv
COPY data/processed/lc_views/ data/processed/lc_views/
COPY outputs/figures/ outputs/figures/
COPY outputs/predictions/ outputs/predictions/
COPY outputs/metrics/ outputs/metrics/

EXPOSE 8000
CMD ["uvicorn", "src.serving.api:app", "--host", "0.0.0.0", "--port", "8000"]
