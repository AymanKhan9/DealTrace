"""Round-trip one already-public V5 smoke contract before opening V6 validation."""

from ..bench5.common import OUT, load
from ..bench5.contract import read
from ..bench5.flan import Flan
from ..bench5.prep import trained as parent
from .run import interpret, prompts, validate_hits
from .train import trained

if __name__ == "__main__":
    model = trained()
    q, dev, _ = read("dev")
    d = min(dev, key=lambda a: a.key)
    data = load(OUT / "v5-nli-dev" / "retrieved" / f"{d.id}.json")
    validate_hits(d, data)
    result = interpret(data, d, q, prompts(Flan(), data, d, q), parent()[0], model)
    print("Verified", len(result["trials"]), "claims", model.model_hash())
