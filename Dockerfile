# Playwright's own image already has Chromium and all its OS-level
# dependencies pre-installed — this is what avoids needing `apt-get`/
# `sudo` at build time, which is what failed on Render's plain Python
# environment. The version here must match the playwright version
# pinned in requirements.txt, or Playwright won't find the browser.
FROM mcr.microsoft.com/playwright/python:v1.48.0-noble

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000
CMD ["sh", "-c", "uvicorn api:app --host 0.0.0.0 --port ${PORT:-8000}"]
