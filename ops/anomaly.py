"""Run a reproducible offline anomaly benchmark. No incident labels during training."""
import json
from sklearn.ensemble import IsolationForest
from sklearn.metrics import confusion_matrix, precision_score, recall_score
from monitor import generate


def features(s):
    # Four risk flags are omitted. Use observed login and directory signals only.
    return [s.failed, s.latency, s.directory_ms, s.cert_days, s.ready]


def evaluate():
    from itertools import islice
    train = [features(s) for seed in range(30) for s in islice(generate(seed),20)]
    model = IsolationForest(random_state=42, n_estimators=128, contamination=0.01)
    model.fit(train)
    samples = [s for seed in range(100,120) for s in generate(seed)]
    actual = [int(24<=s.minute<32 or 46<=s.minute<55 or
                  68<=s.minute<74 or 92<=s.minute<100) for s in samples]
    flags = (model.predict([features(s) for s in samples]) == -1).astype(int)
    tn,fp,fn,tp = confusion_matrix(actual, flags).ravel()
    by_type = {name:sum(int(f) for s,f in zip(samples,flags) if start<=s.minute<end)
               for name,start,end in [("login",24,32),("latency",46,55),
                                      ("certificate",68,74),("outage",92,100)]}
    return dict(training=len(train),evaluation=len(samples),true_positive=int(tp),
                false_positive=int(fp),false_negative=int(fn),true_negative=int(tn),
                precision=round(float(precision_score(actual,flags,zero_division=0)),4),
                recall=round(float(recall_score(actual,flags)),4), detected_by_type=by_type)


if __name__=="__main__":
    print(json.dumps(evaluate(),indent=2))
