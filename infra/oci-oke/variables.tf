variable "region" {
  type        = string
  description = "OCI region, selected by the operator."
}
variable "oci_profile" {
  type        = string
  default     = "DEFAULT"
  description = "Profile in the local OCI configuration."
}
variable "compartment_id" {
  type        = string
  description = "Existing dedicated OCI compartment OCID."
  validation {
    condition     = startswith(var.compartment_id, "ocid1.compartment.")
    error_message = "Use an existing dedicated compartment OCID, not the tenancy root."
  }
}
variable "availability_domains" {
  type        = set(string)
  description = "One or more actual availability domain names in the selected region."
  validation {
    condition     = length(var.availability_domains) > 0
    error_message = "Supply at least one availability domain."
  }
}
variable "kubernetes_version" {
  type        = string
  description = "Actual OKE-supported Kubernetes version for the region."
  validation {
    condition     = can(regex("^v1\\.[0-9]+\\.[0-9]+$", var.kubernetes_version))
    error_message = "Supply a full supported version, e.g. v1.32.1 (illustrative only)."
  }
}
variable "node_image_id" {
  type        = string
  description = "OKE-compatible image OCID for the region, architecture and selected version."
  validation {
    condition     = startswith(var.node_image_id, "ocid1.image.")
    error_message = "Supply a valid image OCID."
  }
}
variable "node_shape" {
  type        = string
  default     = "VM.Standard.E4.Flex"
  description = "Available flexible OKE worker shape; match the image architecture."
  validation {
    condition     = endswith(var.node_shape, ".Flex")
    error_message = "This lab uses flexible shapes only."
  }
}
variable "node_count" {
  type    = number
  default = 2
  validation {
    condition     = var.node_count >= 1 && var.node_count <= 3 && floor(var.node_count) == var.node_count
    error_message = "Choose one to three worker nodes for this lab."
  }
}
variable "node_ocpus" {
  type    = number
  default = 2
  validation {
    condition     = var.node_ocpus >= 1 && var.node_ocpus <= 4
    error_message = "Choose 1-4 OCPUs per node."
  }
}
variable "node_memory_gbs" {
  type    = number
  default = 8
  validation {
    condition     = var.node_memory_gbs >= 4 && var.node_memory_gbs <= 32
    error_message = "Choose 4-32 GB per worker."
  }
}
variable "admin_cidr" {
  type        = string
  description = "Trusted public IPv4 address of the administrator as a /32; never global access."
  validation {
    condition     = can(cidrnetmask(var.admin_cidr)) && endswith(var.admin_cidr, "/32")
    error_message = "The endpoint must be restricted to a single IPv4 /32."
  }
}
variable "allow_cloud_resources" {
  type        = bool
  default     = false
  description = "Explicit operator acknowledgment that an applied plan can incur OCI charges."
}
