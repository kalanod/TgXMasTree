FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/opt/tgtree/src
WORKDIR /opt/tgtree
COPY src/bot/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY src/bot ./src/bot
COPY src/common ./src/common

USER 10001:10001
CMD ["python", "-m", "bot.main"]
