"""Rank known response procedures locally and return the text and its source."""
from functools import lru_cache
from sklearn.feature_extraction.text import TfidfVectorizer
from monitor import BOOK


@lru_cache(maxsize=1)
def index():
    vectorizer = TfidfVectorizer(ngram_range=(1,2),stop_words="english")
    corpus = [name+" "+record[1] for name,record in BOOK.items()]
    return vectorizer, vectorizer.fit_transform(corpus)


def retrieve(observation):
    vectorizer, matrix = index()
    similarities = (matrix @ vectorizer.transform([observation]).T).toarray().ravel()
    top = sorted(range(len(BOOK)),key=lambda i:-similarities[i])
    first,second = top[:2]
    if similarities[first]<0.12 or similarities[first]-similarities[second]<0.05:
        return {"match":False,"reason":"Insufficient evidence. Ask an operator to review."}
    topic = list(BOOK)[first]
    return {"match":True,"source":"monitor.py / BOOK / "+topic,
            "cosine_similarity":round(float(similarities[first]),3),
            "procedure":BOOK[topic][1]}
