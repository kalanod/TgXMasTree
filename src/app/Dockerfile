FROM mwader/static-ffmpeg:9.0.2-1 AS ffmpeg
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/opt/tgtree/src
WORKDIR /opt/tgtree

COPY --from=ffmpeg /ffmpeg /ffprobe /usr/local/bin/

COPY src/app/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY src/app ./src/app
COPY src/common ./src/common
COPY --chmod=0755 src/app/tgtree /usr/local/bin/tgtree

USER 10001:10001
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
