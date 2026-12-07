FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home --uid 10001 bot && mkdir -p /app/data && chown bot:bot /app/data
COPY --chown=bot:bot bot.py store.py evolution.py passport.py ./
USER bot
CMD ["python", "-u", "bot.py"]
