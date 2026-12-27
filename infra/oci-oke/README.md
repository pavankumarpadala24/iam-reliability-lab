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

### Stage 1: Read-only account discovery and Terraform plan

On macOS, install the OCI CLI if needed:

```bash
brew install oci-cli
oci --version
terraform version
```

Use an existing authorized API-key profile in `~/.oci/config`. If you
do not have one, run `oci setup config` locally and register its generated
**public** signing key in your own OCI Console user settings (API Keys).
Never share the private key or your config file. If no dedicated active
compartment is available, create one in the OCI Console or request access
from the tenancy administrator. The script does not create compartments.

From the IAM Reliability Lab repository root, run:

```bash
python3 scripts/oci_preflight.py
```

Use `--profile PROFILE --region REGION` if the default profile or region
is not the intended target. The helper lists accessible compartments,
availability domains, supported cluster versions, and node pool options
filtered by Kubernetes version and architecture. It prompts for a flexible
shape, image and worker capacity, and a single trusted public IPv4 address
for the Kubernetes API. Prefer an OKE-optimized image matching the selected
architecture. Review the recommended capacity (two workers with 1 OCPU and
8 GB RAM each, 50 GB boot disk each) against your actual quota and budget.
The helper makes no cloud changes and saves `lab.tfvars.json` with mode
0600 and `allow_cloud_resources=false`. It refuses to overwrite an existing
file. All account-specific values stay local.

Check the selected shape, region and volume sizes against the
[OCI cost estimator](https://www.oracle.com/cloud/costestimator/) and
the tenancy's **Limits, Quotas and Usage**. Basic OKE does not eliminate
worker, storage or network charges. Free allowances and capacity depend
on the account. The discovery checks do not establish available capacity
or the ability to create every planned resource.

Once these checks are reviewed, run the real provider plan only:

```bash
umask 077
terraform -chdir=infra/oci-oke init
terraform -chdir=infra/oci-oke validate
terraform -chdir=infra/oci-oke plan \
  -input=false -var-file=lab.tfvars.json \
  -var=allow_cloud_resources=true -out=lab.tfplan
terraform -chdir=infra/oci-oke show lab.tfplan
terraform -chdir=infra/oci-oke show -json lab.tfplan | python3 scripts/oci_preflight.py --summarize-plan
```

The last command reports only managed resource types and actions; it does
not expose OCIDs, IPs, passwords or other values. Share that summary for the
deployment review, never the raw plan, state or variables. If discovery,
validation or planning fails, stop and diagnose the reason. The local
variable file still has the cloud gate set to false; the explicit override
is scoped to this plan.

### Stage 2: Cloud deployment only after plan and cost approval

After reviewing the exact saved plan, costs, quotas and permission scope,
and only when you intend to create the cloud resources, apply the saved plan.
Terraform plans do not reserve capacity and can become stale.

```bash
terraform -chdir=infra/oci-oke apply lab.tfplan
```

Use a dedicated kubeconfig for this lab. Run the output command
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
update. API access is restricted to the operator /32 and worker subnet.
Worker nodes run on private IPs with NAT egress and Oracle Services routing.
The cluster uses Flannel overlay. Do not assume Kubernetes NetworkPolicy
enforcement without a compatible policy engine. No cross-region or
multi-cluster failover is included.

## Deploy BankFlow

Use the Helm chart in the existing [BankFlow repository](https://github.com/pavankumarpadala24/BankFlow),
default branch `main`. Build and publish both images to an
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
terraform -chdir=infra/oci-oke plan -destroy -var-file=lab.tfvars.json -var=allow_cloud_resources=true -out=destroy.tfplan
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
