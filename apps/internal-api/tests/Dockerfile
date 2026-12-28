# Test image for the internal services API.
# Mirrors app01: Ubuntu 20.04, Python 3.8 and the distribution Python packages only.
# Build context is apps/internal-api (see smoke.sh).
FROM ubuntu:20.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      python3-flask \
      python3-psycopg2 \
      python3-redis \
      python3-ldap3 \
      python3-yaml \
      python3-jwt \
      python3-requests \
 && rm -rf /var/lib/apt/lists/*

RUN useradd --system --create-home --home-dir /home/svcapi --shell /usr/sbin/nologin svcapi \
 && mkdir -p /opt/internal-api /etc/battleworld /var/lib/internal-api /srv/battleworld \
 && chown -R svcapi:svcapi /var/lib/internal-api

COPY app.py /opt/internal-api/
COPY config.sample.json /opt/internal-api/

ENV BW_API_CONFIG=/etc/battleworld/internal-api.json
USER svcapi
WORKDIR /opt/internal-api
EXPOSE 8000
CMD ["python3", "/opt/internal-api/app.py"]
