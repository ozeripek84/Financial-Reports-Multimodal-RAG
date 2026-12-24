"""Search with Qdrant, in a folder on this computer: by words and by meaning, inside one report."""

import re
import uuid
from dataclasses import asdict

from fastembed import SparseTextEmbedding, TextEmbedding
from qdrant_client import QdrantClient, models

from . import config
from .fetch import Report
from .figures import figures
from .parse import Piece, pieces, size

MEANING, WORDS = "BAAI/bge-small-en-v1.5", "Qdrant/bm25"


class Index:
    """One collection per way of parsing. A report is parsed and added when it is needed for the first time."""

    def __init__(self, method: str = "whole", folder=None, describe=None) -> None:
        """`describe` turns the picture of a page into text; without it charts are not searched."""
        self.method, self.describe = method, describe
        self.by = "both"  # words | meaning | both; the two single ones are there for the comparison
        options = {"cache_dir": str(config.CACHE / "models"), "threads": config.THREADS}
        self.meaning, self.words = TextEmbedding(MEANING, **options), SparseTextEmbedding(WORDS, **options)
        self.db = QdrantClient(path=str(folder or config.CACHE / "qdrant" / method))
        if not self.db.collection_exists(method):
            self.db.create_collection(
                method,
                vectors_config={
                    "meaning": models.VectorParams(
                        size=self.db.get_embedding_size(MEANING), distance=models.Distance.COSINE
                    )
                },
                sparse_vectors_config={"words": models.SparseVectorParams(modifier=models.Modifier.IDF)},
            )

    def add(self, report: Report) -> None:
        if self.db.count(self.method, count_filter=within(report.name)).count:
            return
        found = pieces(report, self.method)
        if self.describe:
            found += figures(report, self.describe)
        meaning = self.meaning.embed([gist(p) for p in found], batch_size=16)
        words = self.words.embed([p.text for p in found])
        self.db.upsert(
            self.method,
            [
                models.PointStruct(
                    id=str(uuid.uuid5(uuid.NAMESPACE_URL, piece.id)),
                    vector={"meaning": m.tolist(), "words": models.SparseVector(**w.as_object())},
                    payload=asdict(piece),
                )
                for piece, m, w in zip(found, meaning, words, strict=True)
            ],
        )

    def search(self, report: str, query: str, limit: int = 10) -> list[Piece]:
        vectors = {}
        if self.by != "words":
            vectors["meaning"] = next(iter(self.meaning.query_embed(query))).tolist()
        if self.by != "meaning":
            vectors["words"] = models.SparseVector(**next(iter(self.words.query_embed(query))).as_object())
        lists = [models.Prefetch(query=v, using=name, limit=30, filter=within(report)) for name, v in vectors.items()]
        fusion = models.FusionQuery(fusion=models.Fusion.RRF)
        hits = self.db.query_points(self.method, prefetch=lists, query=fusion, limit=limit)
        return [Piece(**hit.payload) for hit in hits.points]

    def gather(self, report: str, queries: list[str], limit: int | None = None) -> list[Piece]:
        """The best pieces for several queries, taken in turns until the model's reading budget is full."""
        budget = limit or config.CONTEXT_CHARS
        lists = [self.search(report, query) for query in dict.fromkeys(queries)]
        chosen: dict[str, Piece] = {}
        for rank in range(max(map(len, lists), default=0)):
            for hits in lists:
                if rank < len(hits) and hits[rank].id not in chosen:
                    length = size([hits[rank].text])
                    if length <= budget or not chosen:
                        chosen[hits[rank].id] = hits[rank]
                        budget -= length
        return list(chosen.values())


def within(report: str) -> models.Filter:
    return models.Filter(must=[models.FieldCondition(key="report", match=models.MatchValue(value=report))])


def gist(piece: Piece) -> str:
    """What the meaning search sees. A table is its title and its row names: the amounts say nothing about its topic,
    and the search model reads only the first 512 tokens."""
    if piece.kind != "table":
        return piece.text
    return re.sub(r"\s+", " ", re.sub(r"\|[\s$()\d.,%—–-]*(?=\|)|\||---", " ", piece.text))
