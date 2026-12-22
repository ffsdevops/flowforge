FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home app && mkdir /keys && chown app /keys
COPY . ./api
USER app
CMD ["uvicorn","api.main:app","--no-access-log","--host","0.0.0.0","--port","8000"]
