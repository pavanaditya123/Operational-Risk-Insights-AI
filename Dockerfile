FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && python -m spacy download en_core_web_sm
COPY src ./src
COPY main.py risk_analysis.py ./
COPY scripts ./scripts
# Mount your data at /app/data and collect results from /app/outputs:
#   docker run --rm -v "$PWD/data:/app/data" -v "$PWD/outputs:/app/outputs" risk-insights --input data/reports.csv --workers 0
ENTRYPOINT ["python", "main.py"]
