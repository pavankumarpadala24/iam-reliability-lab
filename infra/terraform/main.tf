locals {
  prefix  = "iam-infra-lab"
  private = abspath("${path.module}/.private")
  config  = abspath(path.module)
}

resource "docker_network" "lab" {
  name = "${local.prefix}-net"
}

resource "docker_volume" "primary" {
  name = "${local.prefix}-primary"
}

resource "docker_volume" "standby" {
  name = "${local.prefix}-standby"
}

resource "docker_image" "postgres" {
  name         = "postgres:16-alpine"
  keep_locally = true
}

resource "docker_image" "prometheus" {
  name         = "prom/prometheus:v3.5.0"
  keep_locally = true
}

resource "docker_image" "alertmanager" {
  name         = "prom/alertmanager:v0.28.1"
  keep_locally = true
}

resource "docker_image" "exporter" {
  name = "iam-infra-lab-exporter:local"
  build {
    context = "${local.config}/exporter"
  }
  triggers = {
    source = sha256(join("", [for f in sort(fileset("${path.module}/exporter", "*")) : filesha256("${path.module}/exporter/${f}")]))
  }
}

resource "docker_container" "primary" {
  name  = "${local.prefix}-primary"
  image = docker_image.postgres.image_id
  env = [
    "POSTGRES_DB=iam",
    "POSTGRES_USER=iamlab",
    "POSTGRES_PASSWORD_FILE=/run/secrets/db_password",
  ]
  command = ["postgres", "-c", "wal_level=replica", "-c", "max_wal_senders=5", "-c", "max_replication_slots=5", "-c", "max_slot_wal_keep_size=256MB"]
  networks_advanced {
    name    = docker_network.lab.name
    aliases = ["primary"]
  }
  volumes {
    volume_name    = docker_volume.primary.name
    container_path = "/var/lib/postgresql/data"
  }
  volumes {
    host_path      = "${local.config}/postgres/init.sh"
    container_path = "/docker-entrypoint-initdb.d/10-init.sh"
    read_only      = true
  }
  dynamic "volumes" {
    for_each = toset(["db_password", "replication_password", "monitor_password"])
    content {
      host_path      = "${local.private}/${volumes.value}"
      container_path = "/run/secrets/${volumes.value}"
      read_only      = true
    }
  }
}

resource "docker_container" "standby" {
  name       = "${local.prefix}-standby"
  image      = docker_image.postgres.image_id
  entrypoint = ["/bin/sh", "/start-standby.sh"]
  # Explicit ordering; script also waits for the primary's TCP socket.
  depends_on = [docker_container.primary]
  networks_advanced {
    name    = docker_network.lab.name
    aliases = ["standby"]
  }
  volumes {
    volume_name    = docker_volume.standby.name
    container_path = "/var/lib/postgresql/data"
  }
  volumes {
    host_path      = "${local.config}/postgres/standby.sh"
    container_path = "/start-standby.sh"
    read_only      = true
  }
  volumes {
    host_path      = "${local.private}/replication_password"
    container_path = "/run/secrets/replication_password"
    read_only      = true
  }
}

resource "docker_container" "exporter" {
  name       = "${local.prefix}-exporter"
  image      = docker_image.exporter.image_id
  depends_on = [docker_container.primary, docker_container.standby]
  networks_advanced {
    name    = docker_network.lab.name
    aliases = ["exporter"]
  }
  volumes {
    host_path      = "${local.private}/monitor_password"
    container_path = "/run/secrets/monitor_password"
    read_only      = true
  }
  ports {
    internal = 9105
    external = 9105
    ip       = "127.0.0.1"
  }
}

resource "docker_container" "alertmanager" {
  name       = "${local.prefix}-alertmanager"
  image      = docker_image.alertmanager.image_id
  depends_on = [docker_container.exporter]
  command    = ["--config.file=/etc/alertmanager/alertmanager.yml", "--storage.path=/alertmanager"]
  networks_advanced {
    name    = docker_network.lab.name
    aliases = ["alertmanager"]
  }
  volumes {
    host_path      = "${local.config}/monitoring/alertmanager.yml"
    container_path = "/etc/alertmanager/alertmanager.yml"
    read_only      = true
  }
  ports {
    internal = 9093
    external = 9096
    ip       = "127.0.0.1"
  }
}

resource "docker_container" "prometheus" {
  name       = "${local.prefix}-prometheus"
  image      = docker_image.prometheus.image_id
  depends_on = [docker_container.alertmanager, docker_container.exporter]
  command    = ["--config.file=/etc/prometheus/prometheus.yml", "--storage.tsdb.path=/prometheus", "--storage.tsdb.retention.time=1d"]
  networks_advanced {
    name    = docker_network.lab.name
    aliases = ["prometheus"]
  }
  volumes {
    host_path      = "${local.config}/monitoring/prometheus.yml"
    container_path = "/etc/prometheus/prometheus.yml"
    read_only      = true
  }
  volumes {
    host_path      = "${local.config}/monitoring/rules.yml"
    container_path = "/etc/prometheus/rules.yml"
    read_only      = true
  }
  ports {
    internal = 9090
    external = 9095
    ip       = "127.0.0.1"
  }
}

output "prometheus_url" {
  value = "http://127.0.0.1:9095"
}

output "alertmanager_url" {
  value = "http://127.0.0.1:9096"
}

output "replication_metrics_url" {
  value = "http://127.0.0.1:9105/metrics"
}
