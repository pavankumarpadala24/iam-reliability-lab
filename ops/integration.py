"""Exercise real service identities inside the local Compose network."""
import os
import time
import httpx


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def wait_for(name, probe, seconds=150):
    deadline = time.monotonic()+seconds
    while time.monotonic() < deadline:
        try:
            if probe():
                print(name,"ready")
                return
        except (httpx.HTTPError, ValueError, KeyError):
            pass
        time.sleep(2)
    raise RuntimeError(name+" did not become ready")


def run():
    base = "http://api:8000"
    realm = "http://keycloak:8080/realms/lab"
    with httpx.Client(timeout=5,trust_env=False) as client:
        wait_for("Keycloak",lambda:client.get(realm+"/.well-known/openid-configuration").is_success)
        wait_for("Review API",lambda:client.get(base+"/ready").is_success)
        auth = {}
        for role in ["observer","operator","reviewer"]:
            response = client.post(realm+"/protocol/openid-connect/token",
                data={"grant_type":"client_credentials","client_id":"lab-"+role,
                      "client_secret":os.environ[role.upper()+"_SECRET"]})
            require(response.status_code==200,role+" token request failed")
            auth[role] = {"Authorization":"Bearer "+response.json()["access_token"]}
        endpoint = base+"/incidents"
        require(client.get(endpoint).status_code==401,"Anonymous read allowed")
        cases = client.get(endpoint,headers=auth["observer"])
        require(cases.status_code==200 and len(cases.json())==4,"Case read failed")
        runbook = client.post(base+"/triage", headers=auth["observer"],
                              json={"description":"Directory latency"})
        require(runbook.status_code==200 and "Directory latency" in runbook.json()["source"],
                "Unable to retrieve the latency runbook")
        url = endpoint+"/INC-004/"
        def post(role,action):
            return client.post(url+action,headers=auth[role]).status_code
        require(post("observer","acknowledge")==403,"Observer write allowed")
        state = next(c["state"] for c in cases.json() if c["id"]=="INC-004")
        if state=="pending":
            require(post("operator","acknowledge")==200,"Acknowledgement failed")
        require(post("operator","acknowledge")==409,"Duplicate write accepted")
        require(post("operator","approve")==403,"Self-approval allowed")
        if state!="reviewed":
            require(post("reviewer","approve")==200,"Independent review failed")
        history = client.get(base+"/audit",headers=auth["observer"]).json()
        rows = [r for r in history if r["case_id"]=="INC-004"]
        require(sorted(r["revision"] for r in rows)==[1,2] and rows[0]["actor"]!=rows[1]["actor"],
                "Unexpected audit history")
        print("Two independent service identities, two persisted audit events")
        def scraped():
            data = client.get("http://prometheus:9090/api/v1/query",
                              params={"query":"iamlab_storage_ready"}).json()
            return any(r["value"][1]=="1" for r in data["data"]["result"])
        wait_for("Prometheus scrape",scraped)
        wait_for("Grafana dashboard",lambda:client.get(
            "http://grafana:3000/api/dashboards/uid/iam-review").is_success)
        print("Integration checks passed")


if __name__=="__main__":
    run()
