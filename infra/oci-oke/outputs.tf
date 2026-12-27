output "cluster_id" {
  value = oci_containerengine_cluster.lab.id
}
output "node_pool_id" {
  value = oci_containerengine_node_pool.lab.id
}
output "vcn_id" {
  value = oci_core_vcn.lab.id
}
output "region" {
  value = var.region
}
output "kubeconfig_command" {
  value = "oci ce cluster create-kubeconfig --cluster-id ${oci_containerengine_cluster.lab.id} --file ~/.kube/iam-oke-lab --region ${var.region} --token-version 2.0.0 --kube-endpoint PUBLIC_ENDPOINT"
}
