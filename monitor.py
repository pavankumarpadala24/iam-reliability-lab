"""One synthetic minute per sample. All alert decisions use observable signals."""
from dataclasses import dataclass, asdict
from random import Random
from statistics import median

BOOK = {
    "Login failures": ("P2", "Compare denial codes and recent policy changes. Check a known-good test identity. Never relax access rules to clear an alert."),
    "Directory latency": ("P2", "Compare directory latency with end-to-end latency. Check queue depth and connection pool saturation before considering a rollback."),
    "Certificate expiry": ("P3", "Identify the owner and stage a replacement. Verify trust and expiry with the test client before retiring the old certificate."),
    "Directory outage": ("P1", "Stop writes, notify the incident lead and verify the snapshot. Replay revocations on a standby. Require integrity and access checks before reopening.")
}


@dataclass(frozen=True)
class Sample:
    minute: int
    failed: int
    latency: int
    directory_ms: int
    cert_days: int
    ready: int


def generate(seed=42):
    rng = Random(seed)
    for t in range(120):
        failed, latency, lookup = rng.randint(0, 3), rng.randint(110, 170), rng.randint(20, 45)
        days, ready = 60, 1
        if 24 <= t < 32:
            failed = rng.randint(24, 42)
        if 46 <= t < 55:
            lookup = rng.randint(560, 840)
            latency = lookup + 130
        if 68 <= t < 74:
            days = 5
        if 92 <= t < 100:
            ready, failed, lookup, latency = 0, 100, 1800, 2000
        yield Sample(t, failed, latency, lookup, days, ready)


def threshold(values, minimum):
    center = median(values)
    deviation = median(abs(x-center) for x in values)
    return max(minimum, center + 6 * 1.4826 * deviation)


def limits(warmup):
    if len(warmup) < 20:
        raise ValueError("Provide 20 healthy samples")
    return dict(failed=threshold([s.failed for s in warmup], 10),
                latency=threshold([s.latency for s in warmup], 400))


def classify(s, bounds):
    if s.ready not in (0,1) or not 0 <= s.failed <= 100 or min(s.latency,s.directory_ms)<0:
        raise ValueError("Invalid telemetry")
    hits = {}
    if not s.ready:
        # Suppress derivative symptoms of the same outage.
        hits["Directory outage"] = ["readiness failed"]
        if s.failed >= bounds["failed"]:
            hits["Directory outage"].append("failure rate")
        if s.latency >= bounds["latency"]:
            hits["Directory outage"].append("high latency")
    else:
        if s.failed >= bounds["failed"]:
            hits["Login failures"] = ["failure rate"]
        if s.latency >= bounds["latency"]:
            hits["Directory latency"] = ["high latency"]
            if s.directory_ms >= 300:
                hits["Directory latency"].append("slow directory lookup")
    if s.cert_days <= 14:
        hits["Certificate expiry"] = ["renewal due"]
    return hits


def monitor(samples):
    if any(s.minute != n for n,s in enumerate(samples)):
        raise ValueError("Minute sequence is incomplete")
    bounds = limits(samples[:20])
    tickets, active, recent, timeline = [], {}, {}, []
    for s in samples[20:]:
        hits = classify(s, bounds)
        timeline.append(dict(**asdict(s), alerts=hits))
        for name in list(active):
            ticket = active[name]
            if name not in hits and s.minute-ticket["last"] >= 2:
                ticket.update(status="resolved", closed=s.minute)
                del active[name]
        for name, signals in hits.items():
            if name in active:
                active[name].update(last=s.minute)
            elif name in recent or name == "Directory outage":
                ticket = dict(id="INC-%03d" % (len(tickets)+1), title=name,
                              priority=BOOK[name][0], opened=s.minute,
                              start=recent.get(name, s.minute), last=s.minute,
                              closed=None, status="open", evidence=signals, advice=BOOK[name][1])
                active[name] = ticket
                tickets.append(ticket)
        recent = {name:recent.get(name,s.minute) for name in hits}
    return dict(limits=bounds, tickets=tickets, timeline=timeline,
                signals=sum(len(v) for row in timeline for v in row["alerts"].values()))


def metrics(s):
    return {"LoginFailurePct":s.failed,"LoginP95Ms":s.latency,
            "DirectoryReady":s.ready,"CertificateDays":s.cert_days}


def cloud_event(s, stamp):
    values = metrics(s)
    definition = {"Namespace":"IAMLab","Dimensions":[["Service"]],
                  "Metrics":[{"Name":key} for key in values]}
    return {"_aws":{"Timestamp":stamp,"CloudWatchMetrics":[definition]},
            "Service":"demo-directory", **values}
