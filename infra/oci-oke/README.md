# Optional OCI Container Engine for Kubernetes (OKE) lab

This root module is **not** the existing Docker Terraform root. It provisions a
dedicated OCI VCN, gateway/routing and subnet security configuration, Basic OKE
control plane and a managed flexible worker pool. No public application load
balancer, external registry, public worker IPs, inbound SSH, OCI IAM policies,
or persistent workload storage are created by this root.

```mermaid
flowchart LR
  OPS[Operator public IP /32] -->|6443| API[OKE public endpoint subnet]
  API --> WORK[Private worker subnet]
  WORK --> NAT[NAT gateway]
  WORK --> SG[Oracle Services gateway]
  WORK --> POD[BankFlow Helm workloads]
```

## Safe offline verification (no account or OCI credentials)

Install Terraform 1.7+; run from the repo root:

```bash
terraform -chdir=infra/oci-oke init -backend=false
terraform -chdir=infra/oci-oke validate
terraform -chdir=infra/oci-oke test
```

Tests use Terraform's mock OCI provider to check cost acknowledgment, reject
unrestricted API access, and check private workers, cluster type and node count.
They are not a live OCI API, quota, image or connectivity test.

## Explicitly optional paid deployment

**Do not apply without checking the OCI cost estimator, service limits, region
availability and authorization.** Basic cluster type does not imply zero cost:
worker compute, boot volumes, network traffic and other resources can incur
charges, and adding BankFlow can provision storage. No cloud deployment is
performed by CI. Use a dedicated non-production compartment with an
operator-approved OCI IAM policy; no tenancy-wide policies are created here.
Do not commit private keys, config files, plans, state or account identifiers.

1. Install/configure OCI CLI using your own authorized profile. Verify the
   compartment, region, availability domains, supported OKE versions and
   compatible node images using the OCI console or these discovery commands:

   ```bash
   oci iam availability-domain list --compartment-id "$COMPARTMENT_OCID" --all
   oci ce cluster-options get --cluster-option-id all --compartment-id "$COMPARTMENT_OCID"
   oci ce node-pool-options get --node-pool-option-id all --compartment-id "$COMPARTMENT_OCID"
   ```

   Set your region/profile in the OCI CLI config. Choose the same region/profile
   in Terraform. Select an image compatible with the exact Kubernetes version
   and worker architecture; the example version is a placeholder, not a
   guarantee of current regional support.
2. Copy `lab.tfvars.example` to the ignored `lab.tfvars`. Fill in actual values,
   including your trusted public IPv4 address as a /32 and a dedicated
   compartment OCID. Two workers are recommended for the replica lab, but
   choose capacity and cost consciously. One availability domain is supported;
   several require availability and capacity in each.
3. After reviewing costs, explicitly change `allow_cloud_resources` to true:

   ```bash
   terraform -chdir=infra/oci-oke init
   terraform -chdir=infra/oci-oke plan -var-file=lab.tfvars -out=lab.tfplan
   terraform -chdir=infra/oci-oke show lab.tfplan
   # ONLY after reviewing the complete plan and approving costs:
   terraform -chdir=infra/oci-oke apply lab.tfplan
   ```

4. Use a dedicated kubeconfig, not your default cluster. Run the output command
   with your matching OCI CLI profile; the file must not be committed.

   ```bash
   terraform -chdir=infra/oci-oke output -raw kubeconfig_command
   # Execute the printed command after confirming the cluster ID and region.
   export KUBECONFIG="$HOME/.kube/iam-oke-lab"
   kubectl config current-context
   kubectl get nodes -o wide
   kubectl get storageclass
   ```

   A changed public client IP requires an intentional Terraform security-list
   update. API access is restricted to the operator /32 and worker subnet;
   worker nodes run on private IPs with NAT egress and Oracle Services routing.
   The cluster uses Flannel overlay; do not assume Kubernetes NetworkPolicy
   enforcement without a compatible policy engine. No cross-region or
   multi-cluster failover is included.

## Deploy BankFlow

Use the Helm chart in the existing [BankFlow repository](https://github.com/pavankumarpadala24/BankFlow),
branch `oracle-reliability-upgrade`. Build and publish both images to an
authorized registry reachable by the OKE nodes (OCIR is one option); use
immutable image tags/digests appropriate for the worker architecture. For a
private registry create an image-pull secret in the chart namespace. Follow
BankFlow's Kubernetes runbook for secrets, storage, Helm installation and the
HTTPS port-forward. Do not expose the development ledger publicly.

## Cleanup (only after preserving evidence)

First uninstall the BankFlow release and deliberately remove its disposable
PVCs and any registry/other resources created separately. Verify any dynamically
provisioned cloud volume is released according to the storage reclaim policy,
then review a destroy plan in the dedicated OKE root:

```bash
terraform -chdir=infra/oci-oke plan -destroy -var-file=lab.tfvars -out=destroy.tfplan
terraform -chdir=infra/oci-oke show destroy.tfplan
terraform -chdir=infra/oci-oke apply destroy.tfplan
```

Verify the lab resources and volumes are gone in OCI. Existing IAM Docker
resources are unaffected. A real deployment, measured OCI reliability,
managed secrets, cloud cost and cross-failure-domain resiliency remain to be
validated by the operator.

References: [OCI network requirements](https://docs.oracle.com/en-us/iaas/Content/ContEng/Concepts/contengnetworkconfig.htm),
[OCI Terraform cluster](https://registry.terraform.io/providers/oracle/oci/latest/docs/resources/containerengine_cluster),
[OCI Terraform node pool](https://registry.terraform.io/providers/oracle/oci/7.19.0/docs/resources/containerengine_node_pool).
