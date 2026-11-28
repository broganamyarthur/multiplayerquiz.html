FROM python:3.13-slim

# Apply the latest Debian security patches on every build, so the image picks up
# operating system fixes (such as libzstd1) without waiting for a new base image.
RUN apt-get update \
    && apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install the app's packages, then remove pip itself: the running app never needs it,
# and pip bundles its own copies of libraries (urllib3, msgpack) that Trivy flagged.
# Fewer packages in the image means a smaller attack surface.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && pip uninstall -y pip

COPY . .

EXPOSE 5000

RUN useradd --create-home appuser
USER appuser

CMD ["gunicorn", "--workers", "1", "--threads", "100", "--bind", "0.0.0.0:5000", "app:app"]
