FROM python:3.12-slim
RUN pip install --no-cache-dir 'psycopg[binary]==3.2.9'
WORKDIR /app
COPY server.py .
USER 10001
ENTRYPOINT ["python","-u","server.py"]
