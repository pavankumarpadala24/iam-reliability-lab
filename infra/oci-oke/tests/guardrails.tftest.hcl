mock_provider "oci" {
  mock_data "oci_core_services" {
    defaults = {
      services = [{
        id         = "ocid1.service.mock"
        name       = "All Test Services In Oracle Services Network"
        cidr_block = "all-test-services"
      }]
    }
  }
}
variables {
  region               = "us-ashburn-1"
  compartment_id       = "ocid1.compartment.oc1..mock"
  availability_domains = ["mock:US-ASHBURN-AD-1"]
  kubernetes_version   = "v1.32.1"
  node_image_id        = "ocid1.image.oc1.iad.mock"
  admin_cidr           = "192.0.2.1/32"
}
run "reject_without_cost_acknowledgment" {
  command = plan
  expect_failures = [terraform_data.approval]
}
run "reject_world_access" {
  command = plan
  variables {
    allow_cloud_resources = true
    admin_cidr = "0.0.0.0/0"
  }
  expect_failures = [var.admin_cidr]
}
run "private_workers_restricted_access" {
  command = plan
  variables {
    allow_cloud_resources = true
  }
  assert {
    condition = oci_core_subnet.workers.prohibit_public_ip_on_vnic && oci_containerengine_cluster.lab.type == "BASIC_CLUSTER"
    error_message = "Workers must be private and control plane must be Basic."
  }
  assert {
    condition = contains([for r in oci_core_security_list.endpoint.ingress_security_rules : r.source], "192.0.2.1/32") && !contains([for r in oci_core_security_list.endpoint.ingress_security_rules : r.source], "0.0.0.0/0")
    error_message = "Do not allow internet-wide endpoint ingress."
  }
  assert {
    condition = one(oci_containerengine_node_pool.lab.node_config_details).size == 2
    error_message = "Expected exactly two workers by default."
  }
}
