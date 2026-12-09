ARG BASE_IMAGE=python:3.12-slim
FROM ${BASE_IMAGE}

USER root

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1 \
    PYTHONHASHSEED=0

WORKDIR /app
ARG PIP_INDEX_URL
# The worker uses EvalPlus's dataset and runtime modules. Model backends run separately.
RUN python -m pip install --no-cache-dir --no-deps evalplus==0.3.1 \
    && python -m pip install --no-cache-dir numpy==1.26.4 psutil==6.1.1 \
        datasets==3.6.0 pyarrow==19.0.1 pandas==2.2.3 \
        'huggingface-hub<1' appdirs==1.4.4 wget==3.2 tempdir==0.7.1

COPY pyproject.toml ./
COPY src/ ./src/
RUN python -m pip install --no-cache-dir --no-deps .

USER 65532:65532
ENTRYPOINT ["python", "-m", "code_repair.worker"]
