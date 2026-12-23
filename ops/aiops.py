"""Advisory IAM triage. No network, model downloads, credentials or write operations."""
from dataclasses import asdict
from functools import lru_cache
from random import Random

from sklearn.ensemble import RandomForestClassifier

from monitor import BOOK, Sample, classify, generate, limits, monitor
from ops.anomaly import features

NORMAL = "Normal"
LOGIN, DELAY, EXPIRY, DOWN = BOOK
LABELS = (NORMAL, LOGIN, DELAY, EXPIRY, DOWN)
NAMES = ("Failed logins (%)", "Login p95 (ms)", "Directory lookup (ms)",
         "Certificate days left", "Directory ready")
MIN_SCORE = 0.70
MIN_GAP = 0.20
REFERENCE = [2, 140, 32, 60, 1]


def fixtures(seed, size, shifted=False):
    """Choose a latent condition first, then draw noisy, overlapping observations."""
    rng = Random(seed)

    def bounded(mean, sd, lo, hi):
        return min(hi, max(lo, round(rng.gauss(mean, sd))))

    for minute in range(size):
        label = rng.choices(LABELS, [68, 11, 10, 7, 4])[0]
        lookup = bounded(65 if shifted else 43, 25, 5, 200)
        overhead = bounded(145 if shifted else 105, 46, 35, 380)
        failed = bounded(3 if shifted else 2, 2, 0, 10)
        days = rng.randint(15, 120)
        ready = 1
        if label == LOGIN:
            failed = bounded(16 if shifted else 24, 9, 4, 90)
            overhead += rng.randint(0, 90)
        elif label == DELAY:
            lookup = bounded(325 if shifted else 490, 170, 70, 1800)
            failed += rng.randint(0, 7)
        elif label == EXPIRY:
            days = rng.randint(0, 14)
        elif label == DOWN:
            ready = int(rng.random() < (0.18 if shifted else 0.08))
            failed = bounded(82, 19, 28, 100)
            lookup = bounded(1300, 460, 220, 3000)
        elif rng.random() < 0.05:
            # Healthy background activity sometimes produces isolated spikes.
            overhead += rng.randint(120, 420)
            failed += rng.randint(0, 9)
        yield Sample(minute,failed,lookup+overhead,lookup,days,ready), label


@lru_cache(maxsize=1)
def model():
    pairs = list(fixtures(601, 4000))
    forest = RandomForestClassifier(n_estimators=48,max_depth=7,min_samples_leaf=5,
                                    random_state=61,n_jobs=1)
    return forest.fit([features(row) for row,_ in pairs], [y for _,y in pairs])


@lru_cache(maxsize=1)
def baseline():
    return limits(list(generate())[:20])


def route(scores, rules):
    """An analyst always sees active rules, even if the model disagrees."""
    ordered = sorted(scores,key=scores.get,reverse=True)
    winner, second = ordered[:2]
    if len(rules)>1:
        return "review", "Several independent alerts need separate review."
    if scores[winner]<MIN_SCORE or scores[winner]-scores[second]<MIN_GAP:
        return "review", "The leading class is uncertain."
    if rules and winner not in rules:
        return "review", "The alert rule and the model disagree."
    if winner == NORMAL:
        return "normal", "No alert rule fired and the model favors normal operation."
    if not rules:
        return "watch", "Model-only signal. Check another observation before escalating."
    return "supported", "The model and alert rule agree. Confirm the evidence with an operator."


def assess(s):
    values = features(s)
    forest = model()
    rows = [values]
    for i, reference in enumerate(REFERENCE):
        changed = values.copy()
        changed[i] = reference
        rows.append(changed)
    estimates = forest.predict_proba(rows)
    scores = dict(zip(forest.classes_.tolist(),estimates[0].tolist()))
    winner = max(scores, key=scores.get)
    index = list(forest.classes_).index(winner)
    evidence = sorted([dict(metric=NAMES[i], observed=value, reference=REFERENCE[i],
                           score_drop=round(float(scores[winner]-estimates[i+1][index]),4))
                       for i,value in enumerate(values)],key=lambda v:-v["score_drop"])
    rules = classify(s,baseline())
    outcome,reason = route(scores,rules)
    topics = list(rules)
    if outcome=="watch":
        topics = [winner]
    return dict(hypothesis=winner, scores={label:round(weight,5) for label,weight in scores.items()},
                decision=outcome,reason=reason,evidence=evidence,
                alerts=rules,procedures=[dict(topic=k,priority=BOOK[k][0],
                  source="monitor.py / BOOK / "+k, text=BOOK[k][1]) for k in topics],
                advisory_only=True)


def replay_case(case_id):
    stream = list(generate())
    event = next((t for t in monitor(stream)["tickets"] if t["id"]==case_id),None)
    if event is None:
        raise KeyError(case_id)
    row = stream[event["opened"]]
    return dict(case_id=case_id,source="synthetic replay at incident opening",
                sample=asdict(row), **assess(row))
