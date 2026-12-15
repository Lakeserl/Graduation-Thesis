# Stage 1: Build zero-dependency Rust core (vsl_core_rs)
FROM rust:1.83-slim AS rust-builder

WORKDIR /build/rust_core
COPY rust_core/ .
RUN cargo build --release

# Stage 2: Slim Python 3.12 runtime
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    # Keep 1 worker until _video_jobs / model registry are externalized to Redis
    UVICORN_WORKERS=1

WORKDIR /app

# Minimal system libraries for OpenCV/MediaPipe headless & runtime linking
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY . .
# Copy compiled Rust cdylib into expected release path
RUN mkdir -p /app/rust_core/target/release
COPY --from=rust-builder /build/rust_core/target/release/libvsl_core_rs.so /app/rust_core/target/release/libvsl_core_rs.so

RUN chmod +x /app/start.sh

EXPOSE 8080

CMD ["/app/start.sh"]
