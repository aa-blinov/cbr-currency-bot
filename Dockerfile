FROM python:3.15.2-slim

ENV PYTHONPATH=/workspace

WORKDIR /workspace

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY tests/ ./tests/
COPY pytest.ini ./

RUN mkdir -p logs data

CMD ["python", "-m", "app"]
