# AudioCool Desktop's server in a container (deploy/helm/audiocool runs it in a cluster).
#
#   docker build -f desktop/Dockerfile --build-arg FLAVOUR=cpu  -t audiocool-desktop:1.1.0-cpu  desktop
#   docker build -f desktop/Dockerfile --build-arg FLAVOUR=cuda -t audiocool-desktop:1.1.0-cuda desktop
#
# FLAVOUR picks the PyTorch build: "cpu" for nodes without a GPU (the smaller image), "cuda"
# for NVIDIA GPUs (CUDA 12.8, as run.sh installs; the driver comes from the node). Every package
# is pinned with its SHA-256 in docker/requirements-<flavour>.lock (docker/lock.sh writes them).
#
# It runs as user 10001 and writes nowhere but its mounts:
#   /library   the library of sessions          ($AUDIOCOOL_LIBRARY)
#   /settings  config.json, jobs.db, people.json ($AUDIOCOOL_HOME)
#   /models    the models, filled once by python -m audiocool_desktop.model_volume ($HF_HOME is
#              /models/huggingface); read-only is enough, and the server doesn't download
#   /tmp       uploads being imported, audio being worked on, numba's cache, and what the
#              optional engines' Triton and PyTorch compile (~/.triton, /tmp/torchinductor_*)
# so it can run with a read-only root file system. No model is in the image.
#
# Left out, and carried by the models volume instead: llama.cpp, with the summary model
# (summaries.py), and the environments of the optional engines that run in environments of their
# own (docs/desktop/engines.md, "Set them up"): Pandemonium's (6.9 GB, with PyTorch 2.14 and NeMo),
# and the hybrid engine's three (NeMo's, SE-DiCoW's and Cohere Transcribe 2.0's, about 20 GB). The
# volume's "pandemonium" and "hybrid" parts make them with this image's Python from their locks,
# docker/requirements-{pandemonium,sedicow,cohere}.lock, the only files of them in the image. All
# of it needs the cuda flavour and a GPU, and the cuda flavour has C and C++ compilers too (below).

ARG PYTHON_IMAGE=python:3.12.14-slim-trixie@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f

FROM ${PYTHON_IMAGE} AS packages
ARG FLAVOUR=cpu
COPY docker/requirements-cpu.lock docker/requirements-cuda.lock /tmp/
# pip has no index per package, so both indexes are named here; the lock says which index each
# package was locked from, and --require-hashes takes only the very files it hashed, wherever
# they are served from.
RUN case "$FLAVOUR" in \
      cpu) index=https://download.pytorch.org/whl/cpu ;; \
      cuda) index=https://download.pytorch.org/whl/cu128 ;; \
      *) echo "FLAVOUR is cpu or cuda, not $FLAVOUR" >&2; exit 1 ;; \
    esac \
 && python -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir --disable-pip-version-check --require-hashes --no-deps --only-binary :all: \
      --index-url https://pypi.org/simple --extra-index-url "$index" -r "/tmp/requirements-$FLAVOUR.lock" \
 && /opt/venv/bin/pip uninstall --yes --disable-pip-version-check pip

FROM ${PYTHON_IMAGE}
ARG FLAVOUR=cpu
# libgomp: OpenMP, which llama.cpp's build needs (the summary model, cuda flavour).
RUN apt-get update \
 && apt-get install --yes --no-install-recommends libgomp1=14.2.0-19 \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10001 audiocool \
 && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /tmp --shell /usr/sbin/nologin audiocool \
 && mkdir -p /library /settings /models /opt/audiocool/desktop/.cache/summaries \
 && chown 10001:10001 /library /settings /models
COPY --from=packages /opt/venv /opt/venv
# gcc and the C library's headers, in the cuda flavour only (217 MB): the Pandemonium engine's
# Triton builds its CUDA driver module, and NeMo's own Triton kernels, with a C compiler the first
# time they are used (into /tmp). Without one, Pandemonium can't run on a GPU. libc6-dev brings
# the C library up to its own version (from the base image's 2.41-12+deb13u4). g++ for the models
# Job: one of the packages of the hybrid engine's SE-DiCoW (meeteval, a C++ extension) comes as
# source only, and is built where its environment is made. After the packages, so that their
# layer stays the one built before.
RUN if [ "$FLAVOUR" = cuda ]; then \
      apt-get update \
      && apt-get install --yes --no-install-recommends gcc=4:14.2.0-1 g++=4:14.2.0-1 libc6-dev=2.41-12+deb13u6 \
      && rm -rf /var/lib/apt/lists/*; \
    fi
COPY audiocool_desktop /opt/audiocool/desktop/audiocool_desktop
COPY docker/requirements-pandemonium.lock docker/requirements-sedicow.lock docker/requirements-cohere.lock \
     /opt/audiocool/desktop/docker/
RUN /opt/venv/bin/python -m compileall -q /opt/audiocool/desktop/audiocool_desktop

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/opt/audiocool/desktop \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp \
    XDG_CACHE_HOME=/tmp/cache \
    NUMBA_CACHE_DIR=/tmp/numba \
    AUDIOCOOL_LIBRARY=/library \
    AUDIOCOOL_HOME=/settings \
    HF_HOME=/models/huggingface \
    HF_HUB_OFFLINE=1 \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility

LABEL org.opencontainers.image.title="AudioCool Desktop" \
      org.opencontainers.image.description="AudioCool Desktop's server (${FLAVOUR} build of PyTorch)" \
      org.opencontainers.image.version="1.1.0"

USER 10001:10001
WORKDIR /tmp
EXPOSE 8765
# --no-prefetch: the models are on /models already, and the server is offline.
CMD ["python", "-m", "audiocool_desktop", "--no-prefetch"]
