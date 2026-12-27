#!/usr/bin/env python3
"""Read-only OCI discovery for the existing OKE Terraform root.

Run on the operator's machine with a configured OCI API-key profile.
Never creates cloud resources or invokes Terraform. Configuration stays local.
"""
import argparse
import configparser
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "infra/oci-oke/lab.tfvars.json"
VERSION = re.compile(r"^v1\.(\d+)\.(\d+)$")


def public_cidr(value):
    try:
        address = ipaddress.IPv4Address(value.strip().removesuffix("/32"))
    except ValueError:
        raise ValueError("Enter your current public IPv4 address (a single /32).") from None
    if not address.is_global or address.is_multicast:
        raise ValueError("Use a globally routable unicast IPv4 address, not a private or example IP.")
    return f"{address}/32"


def choose(label, options, ask=input):
    if not options:
        raise ValueError(f"No eligible {label} returned by OCI.")
    print(f"Select {label}:")
    for i, (name, _) in enumerate(options, 1):
        print(f"  {i}. {name}")
    while True:
        raw = ask(f"Number (1-{len(options)}): ").strip()
        if raw.isdecimal() and 1 <= int(raw) <= len(options):
            return options[int(raw) - 1][1]
        print("Invalid selection; choose a listed number.")


def bounded_int(label, default, minimum, maximum, ask=input):
    raw = ask(f"{label} [{default}]: ").strip()
    try:
        value = int(raw or default)
    except ValueError:
        raise ValueError(f"{label} must be an integer.") from None
    if not minimum <= value <= maximum:
        raise ValueError(f"{label} must be between {minimum} and {maximum}.")
    return value


def versions(data):
    result = [v for v in data.get("kubernetes-versions", []) if VERSION.fullmatch(v)]
    return sorted(set(result), key=lambda v: tuple(map(int, VERSION.fullmatch(v).groups())), reverse=True)


def discover(oci, profile, region, ask=input):
    compartments = oci("iam", "compartment", "list", "--all",
                       "--compartment-id-in-subtree", "true", "--access-level", "ACCESSIBLE")
    choices = sorted(
        [(x["name"], x["id"]) for x in compartments
         if x.get("lifecycle-state") == "ACTIVE" and x.get("id", "").startswith("ocid1.compartment.")],
        key=lambda x: (x[0].lower(), x[1]))
    # A tenancy root OCID is deliberately excluded. Operator can inspect the
    # selected compartment and explicitly confirm that it is for training.
    compartment = choose("a dedicated non-production compartment", choices, ask)
    if ask("Confirm this is a dedicated non-production compartment [yes/no]: ").strip().lower() != "yes":
        raise ValueError("No compartment confirmed; stopping.")
    domain_data = oci("iam", "availability-domain", "list", "--compartment-id", compartment, "--all")
    domains = sorted({x["name"] for x in domain_data})
    domain = choose("availability domain", [(d, d) for d in domains], ask)
    cluster = oci("ce", "cluster-options", "get", "--cluster-option-id", "all", "--compartment-id", compartment)
    version = choose("OKE Kubernetes version", [(v, v) for v in versions(cluster)], ask)
    arch = choose("worker CPU architecture", [("ARM64 (Ampere)", "AARCH64"), ("AMD64 (x86)", "X86_64")], ask)
    node = oci("ce", "node-pool-options", "get", "--node-pool-option-id", "all",
               "--compartment-id", compartment, "--node-pool-k8s-version", version,
               "--node-pool-os-arch", arch)
    if version not in versions(node):
        raise ValueError("Selected version is not listed in returned node pool options.")
    # Restrict candidates to shapes whose architecture is known. Do not assume
    # that all shapes returned by the OS-architecture filter match the image.
    prefixes = ("VM.Standard.A",) if arch == "AARCH64" else ("VM.Standard.E", "VM.Standard3.")
    shapes = sorted({s for s in node.get("shapes", []) if s.startswith(prefixes) and s.endswith(".Flex")})
    shape = choose("flexible worker shape", [(s, s) for s in shapes], ask)
    sources = sorted({(s["source-name"], s["image-id"])
                      for s in node.get("sources", [])
                      if s.get("source-type") == "IMAGE"
                      and s.get("source-name") and s.get("image-id", "").startswith("ocid1.image.")})
    image = choose("compatible worker image (prefer an OKE image)", sources, ask)
    count = bounded_int("Workers", 2, 1, 3, ask)
    ocpus = bounded_int("OCPUs per worker", 1, 1, 4, ask)
    memory = bounded_int("GB RAM per worker", 8, 4, 32, ask)
    cidr = public_cidr(ask("Your trusted current public IPv4 (from your Mac/network): "))
    return dict(region=region, oci_profile=profile, compartment_id=compartment,
                availability_domains=[domain], kubernetes_version=version,
                node_image_id=image, node_shape=shape, node_count=count,
                node_ocpus=ocpus, node_memory_gbs=memory, admin_cidr=cidr,
                allow_cloud_resources=False)


def write_private(path, values):
    # Exclusive creation protects any reviewed existing variables and avoids
    # following a symlink. No actual identifiers are printed.
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        json.dump(values, file, indent=2)
        file.write("\n")


def summarize_plan(plan):
    from collections import Counter
    counts = Counter()
    for resource in plan.get("resource_changes", []):
        if resource.get("mode") != "managed":
            continue
        actions = resource["change"]["actions"]
        counts[(resource["type"], ",".join(actions))] += 1
    if not counts:
        raise ValueError("No managed resource changes found in plan.")
    for (kind, actions), number in sorted(counts.items()):
        print(f"{number:2} {actions:15} {kind}")
    if any(actions not in ("create", "no-op") for _, actions in counts):
        raise ValueError("Plan includes changes beyond create/no-op. Review them before any apply.")
    print("PASS: managed actions are create/no-op only. Review the full private plan and costs separately.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="DEFAULT")
    parser.add_argument("--region", help="Override the region in your OCI profile.")
    parser.add_argument("--summarize-plan", action="store_true", help="Read Terraform show -json from stdin; print only types and actions.")
    args = parser.parse_args()
    if args.summarize_plan:
        summarize_plan(json.load(sys.stdin))
        return
    if TARGET.exists() or TARGET.is_symlink():
        raise ValueError(f"{TARGET.name} already exists. Review or rename it locally before discovering again.")
    if shutil.which("oci") is None:
        raise ValueError("OCI CLI missing. On macOS: brew install oci-cli")
    config = configparser.ConfigParser(interpolation=None)
    if not config.read(Path.home() / ".oci/config") or args.profile not in config:
        raise ValueError("Configure an OCI API-key profile locally first (oci setup config).")
    region = args.region or config[args.profile].get("region")
    if not region or not re.fullmatch(r"[a-z0-9-]+", region):
        raise ValueError("Supply your subscribed OCI region via --region or the profile.")

    def oci(*cmd):
        # Do not echo subprocess args or raw API responses. Error details remain
        # available by running the named read-only CLI operation locally.
        operation = " ".join(cmd[:3])
        print(f"Checking {operation}...", flush=True)
        result = subprocess.run(
            ["oci", *cmd, "--profile", args.profile, "--region", region, "--output", "json"],
            text=True, capture_output=True, timeout=120)
        if result.returncode:
            raise ValueError(f"OCI {operation} failed (exit {result.returncode}). Check region, API-key registration and IAM permissions locally.")
        data = json.loads(result.stdout)
        if "data" not in data:
            raise ValueError(f"Unexpected OCI response for {operation}.")
        return data["data"]

    print("Read-only discovery in the selected OCI profile; no cloud resources will be created.")
    values = discover(oci, args.profile, region)
    write_private(TARGET, values)
    print(f"PASS: OCI discovery completed. Private variables saved to {TARGET.relative_to(ROOT)}.")
    print(f"Capacity selected: {values['node_count']} worker(s), {values['node_ocpus']} OCPU(s) and {values['node_memory_gbs']} GB RAM each, 50 GB boot disk each.")
    print("Review account limits, capacity and expected costs. No quota or pricing check has been claimed.")
    print("Cloud resource gate remains false. No Terraform plan or apply has been run.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, EOFError, KeyboardInterrupt, subprocess.TimeoutExpired) as error:
        print(f"Stopped: {error if isinstance(error, ValueError) else type(error).__name__}", file=sys.stderr)
        sys.exit(1)
