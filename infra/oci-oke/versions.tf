terraform {
  required_version = ">= 1.7.0, < 2.0.0"
  required_providers {
    oci = {
      source  = "oracle/oci"
      version = "7.19.0"
    }
  }
}
# Use an OCI CLI profile or supported OCI environment credentials.
# Do not put tenancy credentials, private keys or tokens in this repository.
provider "oci" {
  region              = var.region
  config_file_profile = var.oci_profile
}
