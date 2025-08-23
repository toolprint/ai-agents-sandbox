# Docker Bake configuration for AI Agents Sandbox
# Replaces the images/build.sh script with declarative configuration

variable "IMAGE_TAG" {
  default = "latest"
}

variable "REGISTRY" {
  default = "ai-agents-sandbox"
}

variable "DOCKER_BUILDKIT" {
  default = "1"
}

# Build groups for different use cases
group "default" {
  targets = [
    "devcontainer", 
    "tinyproxy", 
    "docker-dind"
  ]
}

group "all" {
  targets = [
    "tinyproxy-base",
    "devcontainer", 
    "tinyproxy",
    "tinyproxy-registry",
    "docker-dind",
    "devcontainer-dotnet",
    "devcontainer-golang"
  ]
}

group "base" {
  targets = [
    "tinyproxy-base",
    "devcontainer"
  ]
}

group "proxy" {
  targets = [
    "tinyproxy-base", 
    "tinyproxy", 
    "tinyproxy-registry"
  ]
}

group "variants" {
  targets = [
    "devcontainer-dotnet",
    "devcontainer-golang"
  ]
}

# Base images (no dependencies)
target "tinyproxy-base" {
  context = "."
  dockerfile = "images/tinyproxy-base/Dockerfile"
  tags = ["${REGISTRY}/tinyproxy-base:${IMAGE_TAG}"]
  args = {
    IMAGE_TAG = "${IMAGE_TAG}"
    REGISTRY = "${REGISTRY}"
  }
  platforms = ["linux/amd64"]
}

target "devcontainer" {
  context = "."
  dockerfile = "images/devcontainer-base/Dockerfile"
  tags = ["${REGISTRY}/devcontainer:${IMAGE_TAG}"]
  args = {
    IMAGE_TAG = "${IMAGE_TAG}"
    REGISTRY = "${REGISTRY}"
  }
  platforms = ["linux/amd64"]
}

# Service images (depend on base images)
target "tinyproxy" {
  context = "."
  dockerfile = "images/tinyproxy/Dockerfile"
  tags = ["${REGISTRY}/tinyproxy:${IMAGE_TAG}"]
  args = {
    IMAGE_TAG = "${IMAGE_TAG}"
    REGISTRY = "${REGISTRY}"
  }
  platforms = ["linux/amd64"]
  depends_on = ["tinyproxy-base"]
}

target "tinyproxy-registry" {
  context = "."
  dockerfile = "images/tinyproxy-registry/Dockerfile"
  tags = ["${REGISTRY}/tinyproxy-registry:${IMAGE_TAG}"]
  args = {
    IMAGE_TAG = "${IMAGE_TAG}"
    REGISTRY = "${REGISTRY}"
  }
  platforms = ["linux/amd64"]
  depends_on = ["tinyproxy-base"]
}

target "docker-dind" {
  context = "."
  dockerfile = "images/docker-dind/Dockerfile"
  tags = ["${REGISTRY}/docker-dind:${IMAGE_TAG}"]
  args = {
    IMAGE_TAG = "${IMAGE_TAG}"
    REGISTRY = "${REGISTRY}"
  }
  platforms = ["linux/amd64"]
}

# Language-specific variants (depend on devcontainer)
target "devcontainer-dotnet" {
  context = "."
  dockerfile = "images/devcontainer-dotnet/Dockerfile"
  tags = ["${REGISTRY}/devcontainer-dotnet:${IMAGE_TAG}"]
  args = {
    IMAGE_TAG = "${IMAGE_TAG}"
    REGISTRY = "${REGISTRY}"
  }
  platforms = ["linux/amd64"]
  depends_on = ["devcontainer"]
}

target "devcontainer-golang" {
  context = "."
  dockerfile = "images/devcontainer-golang/Dockerfile"
  tags = ["${REGISTRY}/devcontainer-golang:${IMAGE_TAG}"]
  args = {
    IMAGE_TAG = "${IMAGE_TAG}"
    REGISTRY = "${REGISTRY}"
  }
  platforms = ["linux/amd64"]
  depends_on = ["devcontainer"]
}