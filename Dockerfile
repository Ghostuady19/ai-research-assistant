FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 STATIC_DIR=/app/static
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY static ./static
RUN pip install --no-cache-dir .
RUN mkdir -p /app/data/inbox
EXPOSE 8000
CMD ["uvicorn", "research_assistant.main:app", "--host", "0.0.0.0", "--port", "8000"]
