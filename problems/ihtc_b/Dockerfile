FROM discovery-loop-worker:local
USER root
RUN python -m pip install --no-cache-dir ortools==9.15.6755
ENV OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
USER 65532:65532
