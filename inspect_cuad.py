"""Reproduce the CUAD feasibility figures with Python 3, no dependencies or API key."""
from collections import defaultdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from urllib.request import urlopen
from zipfile import ZipFile

URL = "https://raw.githubusercontent.com/TheAtticusProject/cuad/master/data.zip"
SHA = "f8161d18bea4e9c05e78fa6dda61c19c846fb8087ea969c172753bc2f45b999a"

def inspect(data):
    if sha256(data).hexdigest() != SHA:
        raise ValueError("Release archive changed. Verify before using.")
    with ZipFile(BytesIO(data)) as archive:
        test = json.loads(archive.read("test.json"))["data"]
        train = json.loads(archive.read("train_separate_questions.json"))["data"]
    counts = [len(q["answers"]) for doc in test for p in doc["paragraphs"] for q in p["qas"]]
    print(f"Test: {len(test)} contracts, {len(counts)} questions, {sum(counts)} spans")
    print(f"Empty: {counts.count(0)} ({counts.count(0)/len(counts):.2%}). Multi-span: {sum(n>1 for n in counts)}")
    # Training file has one question copy per annotated span. Recombine by category.
    positive = far = multiple = 0
    for doc in train:
        for p in doc["paragraphs"]:
            answers = defaultdict(set)
            for q in p["qas"]:
                category = re.sub(r"_\d+$", "", q["id"].rsplit("__", 1)[1])
                for a in q["answers"]:
                    answers[category].add(a["answer_start"])
            for category, offsets in answers.items():
                positive += 1
                multiple += len(offsets) > 1
                far += max(offsets) - min(offsets) >= 4000
                if "CytodynInc_20200109_10-Q_EX-10.5_" in p["qas"][0]["id"] and category == "Change Of Control":
                    print("Demo training contract:", doc["title"], "change-of-control span starts:", sorted(offsets))
    print(f"Train: {len(train)} contracts, {positive} positive contract/category pairs, {multiple} with multiple distinct starts, {far} with starts >=4000 characters apart")

if __name__ == "__main__":
    if len(sys.argv) > 1:
        inspect(Path(sys.argv[1]).read_bytes())
    else:
        with urlopen(URL, timeout=60) as response:
            inspect(response.read())
