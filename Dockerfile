# Playwright's own image already has Chromium and all its OS-level
# dependencies pre-installed — this is what avoids needing `apt-get`/
# `sudo` at build time, which is what failed on Render's plain Python
# environment. The version here must match the playwright version
# pinned in requirements-docker.txt, or Playwright won't find the browser.
#
# Note: this uses requirements-docker.txt, not requirements.txt — the
# latter pins an old playwright version needed for local Python 3.8
# compatibility, which pulls in a dependency (greenlet) too old to
# have a pre-built wheel for this image's newer Python, breaking the
# build. The container doesn't have that 3.8 constraint, so it uses
# the current playwright version instead.
FROM mcr.microsoft.com/playwright/python:v1.61.0-noble

WORKDIR /app

# Tesseract for OCR (photo/screenshot ingredient extraction). This is a
# normal apt-get, unlike the earlier attempt with Playwright's
# --with-deps — Docker builds run as root by default, so there's no
# repeat of the Render-buildpack sudo/permission failure here.
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-docker.txt .
RUN pip install --no-cache-dir -r requirements-docker.txt

COPY . .

EXPOSE 8000
CMD ["sh", "-c", "uvicorn api:app --host 0.0.0.0 --port ${PORT:-8000}"]