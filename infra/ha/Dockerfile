FROM postgres:16-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv \
    && python3 -m venv /opt/patroni \
    && /opt/patroni/bin/pip install --no-cache-dir 'patroni[etcd3]==4.0.5' 'psycopg2-binary==2.9.10' \
    && rm -rf /var/lib/apt/lists/*
COPY patroni.yml /etc/patroni.yml
COPY start-patroni.sh /usr/local/bin/start-patroni.sh
ENTRYPOINT ["/bin/bash", "/usr/local/bin/start-patroni.sh"]
