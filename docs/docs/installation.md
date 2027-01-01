# Installation

## Optional image verification

To verify a release before running it, copy the full multi-platform digest
(including `sha256:`) from the package version. Use the digest of the image
index, since the build attests the whole index. Sign in to the GitHub CLI
and export `ACINFINITY_EMAIL` and `ACINFINITY_PASSWORD` in your shell first.

```bash
read -r -p 'Release digest: ' digest &&
  image="ghcr.io/lukeevanstech/acinfinity-exporter@${digest}" &&
  gh attestation verify "oci://$image" --repo LukeEvansTech/acinfinity-exporter &&
  docker run -d --name acinfinity-exporter -p 8000:8000 \
    -e ACINFINITY_EMAIL -e ACINFINITY_PASSWORD "$image"
```

This starts the verified image only if the check succeeds. For Compose,
use that same full image reference including the digest as the `image` value.
Skip the tagged Docker command below if you already started the exporter.

## Docker

The simplest way to run the exporter is with Docker:

```bash
docker run -d \
  --name acinfinity-exporter \
  -p 8000:8000 \
  -e ACINFINITY_EMAIL=your@email.com \
  -e ACINFINITY_PASSWORD=yourpassword \
  ghcr.io/lukeevanstech/acinfinity-exporter:1.1.8
```

## Docker Compose

For a more maintainable setup, use Docker Compose:

```yaml
services:
  acinfinity-exporter:
    image: ghcr.io/lukeevanstech/acinfinity-exporter:1.1.8
    container_name: acinfinity-exporter
    restart: unless-stopped
    ports:
      - "8000:8000"
    environment:
      ACINFINITY_EMAIL: your@email.com
      ACINFINITY_PASSWORD: yourpassword
      POLL_INTERVAL: 60
      LOG_LEVEL: INFO
```

Save this as `docker-compose.yml` and run:

```bash
docker compose up -d
```

## Building from Source

If you prefer to build the image yourself:

```bash
git clone https://github.com/LukeEvansTech/acinfinity-exporter.git
cd acinfinity-exporter
docker build -t acinfinity-exporter .
```

Then run your local build:

```bash
docker run -d \
  --name acinfinity-exporter \
  -p 8000:8000 \
  -e ACINFINITY_EMAIL=your@email.com \
  -e ACINFINITY_PASSWORD=yourpassword \
  acinfinity-exporter
```

## Verifying Installation

Once running, verify the exporter is working:

```bash
# Check health endpoint
curl http://localhost:8000/health

# Check metrics endpoint
curl http://localhost:8000/metrics
```

The health endpoint should return `OK` and the metrics endpoint should return Prometheus-formatted metrics.
