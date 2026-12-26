FROM python:3.12-slim
RUN pip install --no-cache-dir snmpsim==1.1.7
RUN useradd -r -u 1000 lab && mkdir -p /data /state && chown lab /data /state
COPY labgen.py /app/labgen.py
USER lab
WORKDIR /app
