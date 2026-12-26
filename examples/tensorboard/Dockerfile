FROM python:3.12-alpine

RUN python -m pip install --no-cache-dir --no-compile --only-binary=:all: tensorboard==2.22.0

ENV HOME=/tmp PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
USER 10001:10001
EXPOSE 6006
CMD ["tensorboard", "--host=0.0.0.0", "--port=6006", "--logdir=/data", "--load_fast=false"]
