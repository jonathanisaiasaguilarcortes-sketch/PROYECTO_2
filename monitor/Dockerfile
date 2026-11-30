FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONUNBUFFERED=1
RUN pip install --no-cache-dir requests
COPY temperature.py .
CMD ["python", "temperature.py"]
