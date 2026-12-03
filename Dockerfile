FROM python:3.11-slim

WORKDIR /app

# Install dependencies first so Docker layer caching works.
# (+cpu torch wheels live on the PyTorch index, not PyPI.)
COPY requirements.txt .
RUN pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt

# Ship only what the API needs: source, config, and the pinned registry.
COPY src/ src/
COPY config.yaml .
COPY models/registry/ models/registry/

EXPOSE 8000
CMD ["uvicorn", "src.serving.api:app", "--host", "0.0.0.0", "--port", "8000"]
