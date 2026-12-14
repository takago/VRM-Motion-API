FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY motion_api/ motion_api/
USER 1000:1000
EXPOSE 28003
HEALTHCHECK --interval=20s --timeout=5s CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:28003/livez', timeout=3)"]
CMD ["python","-m","uvicorn","motion_api.server:app","--host","0.0.0.0","--port","28003","--no-access-log"]
