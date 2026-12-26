locals {
  tags          = { project = "iam-reliability-lab", purpose = "oke-training" }
  vcn_cidr      = "10.42.0.0/16"
  endpoint_cidr = "10.42.0.0/28"
  worker_cidr   = "10.42.16.0/24"
  services_cidr = "10.96.0.0/16"
  pods_cidr     = "10.244.0.0/16"
  regional_service = one(data.oci_core_services.regional.services)
}

resource "terraform_data" "approval" {
  input = var.allow_cloud_resources
  lifecycle {
    precondition {
      condition = var.allow_cloud_resources
      error_message = "Cloud cost gate: review the runbook, estimate costs and explicitly set allow_cloud_resources=true before planning."
    }
  }
}

data "oci_core_services" "regional" {
  filter {
    name   = "name"
    values = ["All .* Services In Oracle Services Network"]
    regex  = true
  }
}

resource "oci_core_vcn" "lab" {
  compartment_id = var.compartment_id
  cidr_blocks    = [local.vcn_cidr]
  display_name   = "iam-oke-lab"
  dns_label      = "iamokelab"
  freeform_tags  = local.tags
  depends_on     = [terraform_data.approval]
}
resource "oci_core_internet_gateway" "endpoint" {
  compartment_id = var.compartment_id
  vcn_id         = oci_core_vcn.lab.id
  display_name   = "iam-oke-endpoint"
  enabled        = true
  freeform_tags  = local.tags
}
resource "oci_core_nat_gateway" "workers" {
  compartment_id = var.compartment_id
  vcn_id         = oci_core_vcn.lab.id
  display_name   = "iam-oke-workers"
  freeform_tags  = local.tags
}
resource "oci_core_service_gateway" "regional" {
  compartment_id = var.compartment_id
  vcn_id         = oci_core_vcn.lab.id
  display_name   = "iam-oke-regional"
  services {
    service_id = local.regional_service.id
  }
  freeform_tags = local.tags
}
resource "oci_core_route_table" "endpoint" {
  compartment_id = var.compartment_id
  vcn_id         = oci_core_vcn.lab.id
  display_name   = "iam-oke-endpoint"
  route_rules {
    destination       = "0.0.0.0/0"
    destination_type  = "CIDR_BLOCK"
    network_entity_id = oci_core_internet_gateway.endpoint.id
  }
  route_rules {
    destination       = local.regional_service.cidr_block
    destination_type  = "SERVICE_CIDR_BLOCK"
    network_entity_id = oci_core_service_gateway.regional.id
  }
  freeform_tags = local.tags
}
resource "oci_core_route_table" "workers" {
  compartment_id = var.compartment_id
  vcn_id         = oci_core_vcn.lab.id
  display_name   = "iam-oke-workers"
  route_rules {
    destination       = "0.0.0.0/0"
    destination_type  = "CIDR_BLOCK"
    network_entity_id = oci_core_nat_gateway.workers.id
  }
  route_rules {
    destination       = local.regional_service.cidr_block
    destination_type  = "SERVICE_CIDR_BLOCK"
    network_entity_id = oci_core_service_gateway.regional.id
  }
  freeform_tags = local.tags
}
resource "oci_core_security_list" "endpoint" {
  compartment_id = var.compartment_id
  vcn_id         = oci_core_vcn.lab.id
  display_name   = "iam-oke-endpoint"
  dynamic "ingress_security_rules" {
    for_each = { admin = { source = var.admin_cidr, port = 6443 }, worker_api = { source = local.worker_cidr, port = 6443 }, worker_tunnel = { source = local.worker_cidr, port = 12250 } }
    content {
      protocol = "6"
      source   = ingress_security_rules.value.source
      tcp_options {
        min = ingress_security_rules.value.port
        max = ingress_security_rules.value.port
      }
    }
  }
  ingress_security_rules {
    protocol = "1"
    source   = local.worker_cidr
    icmp_options {
      type = 3
      code = 4
    }
  }
  egress_security_rules {
    protocol         = "6"
    destination      = local.regional_service.cidr_block
    destination_type = "SERVICE_CIDR_BLOCK"
    tcp_options {
      min = 443
      max = 443
    }
  }
  egress_security_rules {
    protocol    = "6"
    destination = local.worker_cidr
  }
  egress_security_rules {
    protocol    = "1"
    destination = local.worker_cidr
    icmp_options {
      type = 3
      code = 4
    }
  }
  freeform_tags = local.tags
}
resource "oci_core_security_list" "workers" {
  compartment_id = var.compartment_id
  vcn_id         = oci_core_vcn.lab.id
  display_name   = "iam-oke-workers"
  ingress_security_rules {
    protocol = "all"
    source   = local.worker_cidr
  }
  ingress_security_rules {
    protocol = "6"
    source   = local.endpoint_cidr
  }
  ingress_security_rules {
    protocol = "1"
    source   = "0.0.0.0/0"
    icmp_options {
      type = 3
      code = 4
    }
  }
  # Workers need outbound registry/OS/OKE access; no unsolicited internet ingress.
  egress_security_rules {
    protocol    = "all"
    destination = "0.0.0.0/0"
  }
  freeform_tags = local.tags
}
resource "oci_core_subnet" "endpoint" {
  compartment_id             = var.compartment_id
  vcn_id                     = oci_core_vcn.lab.id
  cidr_block                 = local.endpoint_cidr
  display_name               = "iam-oke-endpoint"
  dns_label                  = "endpoint"
  prohibit_public_ip_on_vnic = false
  route_table_id             = oci_core_route_table.endpoint.id
  security_list_ids          = [oci_core_security_list.endpoint.id]
  freeform_tags              = local.tags
}
resource "oci_core_subnet" "workers" {
  compartment_id             = var.compartment_id
  vcn_id                     = oci_core_vcn.lab.id
  cidr_block                 = local.worker_cidr
  display_name               = "iam-oke-workers"
  dns_label                  = "workers"
  prohibit_public_ip_on_vnic = true
  route_table_id             = oci_core_route_table.workers.id
  security_list_ids          = [oci_core_security_list.workers.id]
  freeform_tags              = local.tags
}
resource "oci_containerengine_cluster" "lab" {
  compartment_id     = var.compartment_id
  name               = "iam-oke-lab"
  vcn_id             = oci_core_vcn.lab.id
  kubernetes_version = var.kubernetes_version
  type               = "BASIC_CLUSTER"
  cluster_pod_network_options {
    cni_type = "FLANNEL_OVERLAY"
  }
  endpoint_config {
    is_public_ip_enabled = true
    subnet_id            = oci_core_subnet.endpoint.id
  }
  options {
    kubernetes_network_config {
      pods_cidr     = local.pods_cidr
      services_cidr = local.services_cidr
    }
  }
  freeform_tags = local.tags
}
resource "oci_containerengine_node_pool" "lab" {
  compartment_id     = var.compartment_id
  cluster_id         = oci_containerengine_cluster.lab.id
  name               = "iam-oke-workers"
  kubernetes_version = var.kubernetes_version
  node_shape         = var.node_shape
  node_shape_config {
    ocpus         = var.node_ocpus
    memory_in_gbs = var.node_memory_gbs
  }
  node_config_details {
    size = var.node_count
    dynamic "placement_configs" {
      for_each = var.availability_domains
      content {
        availability_domain = placement_configs.value
        subnet_id           = oci_core_subnet.workers.id
      }
    }
    node_pool_pod_network_option_details {
      cni_type = "FLANNEL_OVERLAY"
    }
  }
  node_source_details {
    source_type             = "IMAGE"
    image_id                = var.node_image_id
    boot_volume_size_in_gbs = 50
  }
  freeform_tags = local.tags
}
