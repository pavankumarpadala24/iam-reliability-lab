terraform {
  required_version = ">= 1.6.0, < 2.0.0"
  required_providers {
    docker = {
      source  = "kreuzwerker/docker"
      version = "3.6.2"
    }
  }
}

# Local Docker Engine only. DOCKER_HOST can select the local desktop socket.
provider "docker" {}
