"""RAG over /docs. Chroma if available, otherwise a pure-Python BM25 index.

Both backends expose the same API:  DocIndex().build()  and  .search(q, k).
"""
import math
import re
from collections import Counter
from typing import Dict, List

from agent.config import REPO_ROOT, env

DOCS_DIR = REPO_ROOT / "docs"


def load_chunks() -> List[Dict]:
    """Split every markdown file in /docs into chunks, one per '## ' section."""
    chunks = []
    for path in sorted(DOCS_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        parts = re.split(r"(?m)^(?=## )", text)
        for i, part in enumerate(p.strip() for p in parts):
            if len(part) < 20:
                continue
            title = part.splitlines()[0].lstrip("# ").strip()
            chunks.append(
                {"id": "%s#%d" % (path.name, i), "source": path.name,
                 "title": title, "text": part}
            )
    return chunks


def _tokens(text: str) -> List[str]:
    return re.findall(r"[a-z0-9_]+", text.lower())


class BM25Index:
    """Small keyword index. Fine for a handful of docs, no downloads needed."""

    def __init__(self, chunks, k1=1.5, b=0.75):
        self.chunks, self.k1, self.b = chunks, k1, b
        self.docs = [Counter(_tokens(c["source"] + " " + c["text"])) for c in chunks]
        self.lens = [sum(d.values()) for d in self.docs]
        self.avg = (sum(self.lens) / len(self.lens)) if self.lens else 1.0
        df = Counter(t for d in self.docs for t in d)
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def search(self, query, k=3):
        q = _tokens(query)
        scored = []
        for i, d in enumerate(self.docs):
            s = 0.0
            for t in q:
                if t in d:
                    tf = d[t]
                    norm = tf + self.k1 * (1 - self.b + self.b * self.lens[i] / self.avg)
                    s += self.idf[t] * tf * (self.k1 + 1) / norm
            if s > 0:
                scored.append((s, self.chunks[i]))
        scored.sort(key=lambda x: -x[0])
        return [dict(c, score=round(s, 3)) for s, c in scored[:k]]


class ChromaIndex:
    def __init__(self, chunks):
        import chromadb  # imported lazily so BM25 works without it

        self.chunks = chunks
        client = chromadb.PersistentClient(path=str(REPO_ROOT / ".agent_db"))
        try:
            client.delete_collection("docs")
        except Exception:
            pass
        self.col = client.get_or_create_collection("docs")
        self.col.upsert(
            ids=[c["id"] for c in chunks],
            documents=[c["text"] for c in chunks],
            metadatas=[{"source": c["source"], "title": c["title"]} for c in chunks],
        )

    def search(self, query, k=3):
        res = self.col.query(query_texts=[query], n_results=min(k, len(self.chunks)))
        out = []
        for doc, meta, dist in zip(
            res["documents"][0], res["metadatas"][0], res["distances"][0]
        ):
            out.append({"source": meta["source"], "title": meta["title"],
                        "text": doc, "score": round(1 - dist, 3)})
        return out


class DocIndex:
    def __init__(self):
        self.backend = None
        self.impl = None

    def build(self):
        chunks = load_chunks()
        want = env("RAG_BACKEND", "auto")
        if want in ("auto", "chroma"):
            try:
                self.impl, self.backend = ChromaIndex(chunks), "chroma"
                return self
            except Exception as exc:  # not installed, or model download blocked
                if want == "chroma":
                    raise
                print("[rag] chroma unavailable (%s); using BM25" % type(exc).__name__)
        self.impl, self.backend = BM25Index(chunks), "bm25"
        return self

    def search(self, query, k=3):
        if self.impl is None:
            self.build()
        return self.impl.search(query, k)


_INDEX = None


def get_index() -> DocIndex:
    global _INDEX
    if _INDEX is None:
        _INDEX = DocIndex().build()
    return _INDEX


def reset_index():
    global _INDEX
    _INDEX = None
