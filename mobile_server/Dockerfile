FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
COPY static ./static
ENV MOBILE_DB=/data/mobile.db
RUN mkdir -p /data && chown nobody /data
VOLUME ["/data"]
EXPOSE 8080
USER nobody
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers"]
