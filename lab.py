"""Run the complete demo with Python 3.10+ and no network dependencies."""
import argparse
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from html import escape
from directory import drill
from monitor import generate, monitor, metrics, cloud_event


def cloud_template():
    root = {"AWSTemplateFormatVersion":"2010-09-09",
            "Description":"Optional IAMLab demo alarms. No actions or log ingestion.",
            "Resources":{}}
    for metric, comparison, threshold in [
        ("LoginFailurePct","GreaterThanOrEqualToThreshold",10),
        ("LoginP95Ms","GreaterThanOrEqualToThreshold",400),
        ("DirectoryReady","LessThanThreshold",1),
        ("CertificateDays","LessThanOrEqualToThreshold",14)]:
        periods = 1 if metric == "DirectoryReady" else 2
        props = dict(MetricName=metric, Namespace="IAMLab", Statistic="Average",
                     Period=60, EvaluationPeriods=periods, DatapointsToAlarm=periods,
                     Threshold=threshold, ComparisonOperator=comparison,
                     Dimensions=[{"Name":"Service","Value":"demo-directory"}],
                     ActionsEnabled=False, TreatMissingData="missing")
        root["Resources"][metric+"Alarm"] = {"Type":"AWS::CloudWatch::Alarm","Properties":props}
    return root


def chart(samples, field, maximum, threshold):
    points = " ".join(f"{s.minute*8},{116-105*getattr(s,field)/maximum:.2f}" for s in samples)
    y = 116-105*threshold/maximum
    return f"""<svg viewBox="0 0 952 128" role="img" aria-label="{field} over 120 minutes">
    <rect width="160" height="121" fill="#e7eef3"/>
    <path d="M0 116H952 M0 63H952 M0 11H952" stroke="#d3dfe6" fill="none"/>
    <path d="M0 {y}H952" stroke="#b94e25" stroke-dasharray="6 5"/>
    <polyline points="{points}" fill="none" stroke="#006d70" stroke-width="3" stroke-linejoin="round"/>
    </svg>"""


def render(samples, results, recovery):
    cards = []
    for t in results["tickets"]:
        s = samples[t["opened"]]
        evidence = " / ".join(t["evidence"])
        end = t["closed"] if t["closed"] is not None else "open"
        cards.append(f"""<details><summary><span>{t['id']} &nbsp; {t['priority']}</span>
        <b>{escape(t['title'])}</b><small>Minute {t['opened']} → {end}</small></summary>
        <section><strong>Signals</strong> &nbsp; {escape(evidence)}<br>
        At minute {s.minute}, {s.failed} of 100 logins failed. P95 latency was {s.latency} ms,
        directory readiness was {s.ready} and the certificate had {s.cert_days} days left.
        <p><strong>Runbook</strong> &nbsp; {escape(t['advice'])}</p>
        First abnormal sample at minute {t['start']}. Last abnormal sample at minute {t['last']}.
        Status &nbsp; <strong>{t['status']}</strong>.</section></details>""")
    template = Path(__file__).with_name("report.html").read_text(encoding="utf8")
    data = dict(signals=results["signals"], tickets=len(cards), incidents="".join(cards),
                fail=chart(samples,"failed",100,results["limits"]["failed"]),
                delay=chart(samples,"latency",2000,results["limits"]["latency"]),
                **recovery)
    for key,value in data.items():
        template = template.replace("{{"+key+"}}", str(value))
    return template


def run(out, seed=42):
    samples = list(generate(seed))
    results = monitor(samples)
    out.mkdir(parents=True, exist_ok=True)
    # An offline exercise associated with the P1 incident. No live failover.
    outage = next(t for t in results["tickets"] if t["title"] == "Directory outage")
    with TemporaryDirectory() as tmp:
        recovery = drill(Path(tmp))
    recovery["incident"] = outage["id"]
    report = dict(seed=seed, **results, recovery=recovery)
    def save(name, value):
        (out/name).write_text(value, encoding="utf8")
    save("report.json", json.dumps(report,indent=2))
    save("index.html", render(samples,results,recovery))
    save("cloudformation.json", json.dumps(cloud_template(),indent=2))
    end = int(time.time())//60*60000
    save("cloudwatch.jsonl", "".join(json.dumps(cloud_event(s,end-(119-s.minute)*60000))+"\n"
                                     for s in samples))
    save("metrics.prom", "".join(f'# TYPE iamlab_{key} gauge\niamlab_{key} {value}\n'
                                 for key,value in metrics(samples[-1]).items()) +
         f"iamlab_incidents_total {len(results['tickets'])}\n"
         f"iamlab_restore_milliseconds {recovery['elapsed_ms']}\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--out",type=Path,default=Path("output"))
    args = parser.parse_args()
    r = run(args.out,args.seed)
    print(r["signals"],"signal observations;",len(r["tickets"]),"incidents")
    print("Recovery:", r["recovery"])
    print("Open", (args.out/"index.html").resolve())
