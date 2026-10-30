FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY archive_consumer.py verify.py ./
CMD ["python", "-u", "archive_consumer.py"]
