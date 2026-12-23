"""Read-only diagnostics and authenticated reviews of synthetic incidents."""
import os
import secrets
import time
from collections import Counter
from contextlib import asynccontextmanager
from threading import Lock
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ops.store import Store, Conflict
from ops.triage import retrieve
from monitor import Sample
from ops.aiops import assess, replay_case
from pydantic import ConfigDict
from pydantic import BaseModel, Field

ROLES = {"lab-observer":"viewer", "lab-operator":"operator", "lab-reviewer":"reviewer"}
bearer = HTTPBearer(auto_error=False)


class Telemetry(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    failed: int = Field(ge=0,le=100,description="Failures per 100 login attempts")
    latency: int = Field(ge=0,le=120000,description="Login p95 in milliseconds")
    directory_ms: int = Field(ge=0,le=120000)
    cert_days: int = Field(ge=-3650,le=3650)
    ready: int = Field(ge=0,le=1)


class Observation(BaseModel):
    description: str = Field(min_length=3, max_length=500)


def oidc_verifier(issuer):
    import jwt
    keys = jwt.PyJWKClient(issuer + "/protocol/openid-connect/certs", timeout=4)

    def verify(token):
        try:
            key = keys.get_signing_key_from_jwt(token)
            claims = jwt.decode(token, key.key, algorithms=["RS256"], issuer=issuer,
                                audience="iam-lab", options={"require":["exp","iat","sub","azp"]})
        except jwt.PyJWKClientConnectionError:
            raise HTTPException(503, "Identity provider unavailable") from None
        except (jwt.PyJWTError, ValueError, TypeError):
            raise HTTPException(401, "Invalid access token") from None
        if claims["azp"] not in ROLES:
            raise HTTPException(403, "Client has no role")
        return claims["sub"], ROLES[claims["azp"]]
    return verify


def local_verifier(tokens):
    if len(set(tokens.values())) != 3 or any(len(v)<24 for v in tokens.values()):
        raise ValueError("Three distinct demo tokens of at least 24 characters are required")

    def verify(token):
        for client, value in tokens.items():
            if secrets.compare_digest(token.encode(),value.encode()):
                return client, ROLES[client]
        raise HTTPException(401, "Invalid access token")
    return verify


def build(store, verify):
    @asynccontextmanager
    async def lifespan(app):
        store.initialize()
        yield

    app = FastAPI(title="IAM Lab • Incident review",version="3.0", lifespan=lifespan)
    counts = Counter()
    lock = Lock()

    @app.middleware("http")
    async def measure(request, call_next):
        start = time.monotonic()
        response = await call_next(request)
        if request.url.path != "/metrics":
            with lock:
                counts[response.status_code] += 1
                counts["seconds"] += time.monotonic() - start
        return response

    def identity(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
        if not credentials:
            raise HTTPException(401, "Bearer token required", headers={"WWW-Authenticate":"Bearer"})
        return verify(credentials.credentials)

    @app.get("/", response_class=HTMLResponse)
    def home():
        return """<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
        <title>IAM Lab / Service</title><style>body{margin:8vh auto;max-width:740px;padding:18px;
        font:18px/1.6 system-ui;color:#12334a}a{color:#006863}li{margin:12px 0}</style>
        <b>IAM RELIABILITY LAB &nbsp; / &nbsp; LOCAL SERVICE</b><h1>Incident review</h1>
        <p>Review four synthetic incidents. An operator acknowledges a case and a separate reviewer
        approves it. No action changes access grants.</p><ul>
        <li><a href="/docs">API explorer</a> — authorize with a lab token to review tickets.</li>
        <li><a href="/ready">Check database readiness</a></li>
        <li><a href="/metrics">Inspect service metrics</a></li></ul>"""

    @app.get("/health")
    def health():
        return {"alive":True}

    def probe():
        try:
            return store.cases()
        except Exception:
            return None

    @app.get("/ready")
    def ready():
        if probe() is None:
            raise HTTPException(503,"Storage unavailable")
        return {"ready":True}

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics():
        data = probe()
        with lock:
            snapshot = counts.copy()
        lines = [f"iamlab_storage_ready {int(data is not None)}",
                 f"iamlab_http_seconds_total {snapshot['seconds']:.6f}"]
        for code in (200,401,403,404,409,503):
            lines.append(f'iamlab_responses_total{{code="{code}"}} {snapshot[code]}')
        for decision in ("normal","review","watch","supported"):
            lines.append(f'iamlab_aiops_total{{decision="{decision}"}} {snapshot[decision]}')
        if data is not None:
            for state in ("pending","acknowledged","reviewed"):
                amount = sum(row["state"] == state for row in data)
                lines.append(f'iamlab_cases{{state="{state}"}} {amount}')
        return "\n".join(lines)+"\n"

    @app.get("/incidents")
    def incidents(user=Depends(identity)):
        return store.cases()

    @app.post("/triage")
    def triage(observation: Observation, user=Depends(identity)):
        return retrieve(observation.description)

    def counted(result):
        with lock:
            counts[result["decision"]] += 1
        return result

    @app.post("/aiops/analyze")
    def analyze(observation: Telemetry, user=Depends(identity)):
        """Rank incident hypotheses from one observation. Never changes review state."""
        return counted(assess(Sample(minute=0,**observation.model_dump())))

    @app.get("/aiops/incidents/{case_id}")
    def incident_explanation(case_id: str, user=Depends(identity)):
        """Replay the opening observation of a synthetic case, without using its label."""
        try:
            return counted(replay_case(case_id))
        except KeyError:
            raise HTTPException(404,"Unknown replay case") from None

    @app.get("/audit")
    def audit(user=Depends(identity)):
        return store.history()

    @app.post("/incidents/{case_id}/{action}")
    def act(case_id:str, action:Literal["acknowledge","approve"], user=Depends(identity)):
        actor, role = user
        if role != {"acknowledge":"operator","approve":"reviewer"}[action]:
            raise HTTPException(403,"Insufficient role")
        try:
            return store.transition(case_id,actor,action)
        except KeyError:
            raise HTTPException(404,"Unknown case") from None
        except Conflict as exc:
            raise HTTPException(409,str(exc)) from None
        except PermissionError:
            raise HTTPException(403,"Independent reviewer required") from None

    return app


def create_app():
    issuer = os.environ.get("LAB_ISSUER")
    if issuer:
        verify = oidc_verifier(issuer)
    else:
        verify = local_verifier({client:os.environ.get("LAB_"+role.upper(),"")
                                 for client,role in ROLES.items()})
    return build(Store(os.getenv("LAB_DATABASE","operations.db")),verify)


if __name__ == "__main__":
    import uvicorn
    if not os.environ.get("LAB_ISSUER"):
        for role in ROLES.values():
            token = secrets.token_urlsafe(32)
            os.environ["LAB_"+role.upper()] = token
            print(f"{role} temporary local token: {token}", flush=True)
    uvicorn.run(create_app(),host="127.0.0.1",port=8000)
