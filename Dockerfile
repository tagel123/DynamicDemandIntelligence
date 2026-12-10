FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY ddi ./ddi
COPY scripts ./scripts
RUN pip install --no-cache-dir ".[postgres]"
ENV DDI_DATABASE_URL=postgresql+psycopg://ddi:ddi@db:5432/ddi
ENTRYPOINT ["ddi"]
CMD ["--help"]
