FROM python:3.12-slim
LABEL org.opencontainers.image.source="https://github.com/Drammeh12/Dirhami"
# PDF=1 (default): Chromium renders the PDF reports and letters, including correctly shaped Arabic.
# PDF=0: a light image for small servers (about 60 MB of memory when idle). Reports and letters
# then open in a print view that the browser saves as PDF.
ARG PDF=1
# MALLOC_ARENA_MAX=2: fewer memory pools across threads, so a small server keeps its memory low.
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080 MALLOC_ARENA_MAX=2
RUN if [ "$PDF" = "1" ]; then apt-get update && apt-get install -y --no-install-recommends chromium fonts-noto-core && rm -rf /var/lib/apt/lists/*; fi
ENV DIRHAMI_CHROMIUM=${PDF:+/usr/bin/chromium}
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Read the public demo files once here, so the server never has to (see dirhami/demo_cache.py).
RUN python -m dirhami.demo_cache
RUN useradd -r -u 10001 dirhami && mkdir -p /app/data && chown -R dirhami /app/data
USER dirhami
EXPOSE 8080
HEALTHCHECK CMD python -c "import urllib.request,os;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8080')+'/health')"
CMD ["python", "-m", "dirhami.server"]
