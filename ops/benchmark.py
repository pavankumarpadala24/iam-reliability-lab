"""Compare ML and rule baselines on identical examples, before any routing guard."""
import json
from collections import Counter
from itertools import islice
from sklearn.ensemble import IsolationForest
from sklearn.metrics import precision_score, recall_score, f1_score, confusion_matrix

from monitor import generate, classify
from ops.anomaly import features
from ops.aiops import NORMAL, LABELS, model, fixtures, baseline, route


def binary(truth, detected):
    tn,fp,fn,tp = confusion_matrix(truth,detected,labels=[False,True]).ravel()
    return dict(tp=int(tp),fp=int(fp),tn=int(tn),fn=int(fn),
                precision=round(float(precision_score(truth,detected,zero_division=0)),4),
                recall=round(float(recall_score(truth,detected,zero_division=0)),4),
                f1=round(float(f1_score(truth,detected,zero_division=0)),4))


def benchmark():
    forest = model()
    pairs = list(fixtures(88021,2000,shifted=True))
    rows = [features(row) for row,_ in pairs]
    labels = [label for _,label in pairs]
    truth = [label!=NORMAL for label in labels]
    trained = [features(s) for seed in range(30) for s in islice(generate(seed),20)]
    isolation = IsolationForest(random_state=42,n_estimators=128,contamination=0.01).fit(trained)
    predictions = forest.predict(rows).tolist()
    rules = [classify(row,baseline()) for row,_ in pairs]
    routes = [route(dict(zip(forest.classes_,p)),r)[0]
              for p,r in zip(forest.predict_proba(rows),rules)]
    return dict(training=4000,evaluation=len(rows),abnormal=sum(truth),
                isolation_original_training=binary(truth,isolation.predict(rows)==-1),
                existing_rules=binary(truth,[bool(r) for r in rules]),
                random_forest=binary(truth,[v!=NORMAL for v in predictions]),
                five_class_macro_f1=round(float(f1_score(labels,predictions,average="macro")),4),
                classes=LABELS,confusion=confusion_matrix(labels,predictions,labels=LABELS).tolist(),
                routes=dict(Counter(routes)))


if __name__=="__main__":
    print(json.dumps(benchmark(),indent=2))
