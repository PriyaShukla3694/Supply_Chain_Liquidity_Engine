
FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

# Install CPU-only PyTorch first.
RUN pip install --no-cache-dir \
    torch==2.14.1+cpu \
    --index-url https://download.pytorch.org/whl/cpu

# Install the remaining project dependencies.
RUN pip install --no-cache-dir -r requirements.txt

# Pre-cache embedding and cross-encoder models so containers work offline at runtime.
RUN python -c "from sentence_transformers import SentenceTransformer, CrossEncoder; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2'); CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2')"

COPY . .

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
