"""Search with Qdrant, in a folder on this computer: by words and by meaning, inside one report.

Every report is a collection of its own. In a shared collection the weight of a word would depend on which other
reports happen to be there, and the same question could get different passages on different days.
"""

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
    """One folder per way of parsing. A report is parsed and added when it is needed for the first time."""

    def __init__(self, method: str = "whole", folder=None, describe=None) -> None:
        """`describe` turns the picture of a page into text; without it charts are not searched."""
        self.method, self.describe = method, describe
        self.by = "both"  # words | meaning | both; the two single ones are there for the comparison
        options = {"cache_dir": str(config.CACHE / "models"), "threads": config.THREADS}
        self.meaning, self.words = TextEmbedding(MEANING, **options), SparseTextEmbedding(WORDS, **options)
        self.db = QdrantClient(path=str(folder or config.CACHE / "qdrant" / method))

    def add(self, report: Report) -> None:
        if self.db.collection_exists(report.name) and self.db.count(report.name).count:
            return
        found = pieces(report, self.method)
        if self.describe:
            found += figures(report, self.describe)
        meaning = self.meaning.embed([gist(p) for p in found], batch_size=16)
        words = self.words.embed([p.text for p in found])
        if not self.db.collection_exists(report.name):
            width = self.db.get_embedding_size(MEANING)
            self.db.create_collection(
                report.name,
                vectors_config={"meaning": models.VectorParams(size=width, distance=models.Distance.COSINE)},
                sparse_vectors_config={"words": models.SparseVectorParams(modifier=models.Modifier.IDF)},
            )
        self.db.upsert(
            report.name,
            [
                models.PointStruct(
                    id=str(uuid.uuid5(uuid.NAMESPACE_URL, piece.id)),
                    vector={"meaning": m.tolist(), "words": models.SparseVector(**w.as_object())},
                    payload=asdict(piece),
                )
                for piece, m, w in zip(found, meaning, words, strict=True)
            ],
        )

    def search(self, report: str, query: str, limit: int = 10, kind: str = "") -> list[Piece]:
        vectors = {}
        if self.by != "words":
            vectors["meaning"] = next(iter(self.meaning.query_embed(query))).tolist()
        if self.by != "meaning":
            vectors["words"] = models.SparseVector(**next(iter(self.words.query_embed(query))).as_object())
        only = models.Filter(must=[models.FieldCondition(key="kind", match=models.MatchValue(value=kind))])
        lists = [
            models.Prefetch(query=v, using=name, limit=30, filter=only if kind else None) for name, v in vectors.items()
        ]
        fusion = models.FusionQuery(fusion=models.Fusion.RRF)
        hits = self.db.query_points(report, prefetch=lists, query=fusion, limit=limit)
        return [Piece(**hit.payload) for hit in hits.points]

    def gather(self, report: str, queries: list[str], limit: int | None = None) -> list[Piece]:
        """The best pieces for several queries, taken in turns until the model's reading budget is full.

        With charts on, the best description of a picture always comes along: a few of them lose against hundreds of
        passages that use the same words."""
        budget = limit or config.CONTEXT_CHARS
        lists = [self.search(report, query) for query in dict.fromkeys(queries)]
        if self.describe:
            lists.insert(0, self.search(report, queries[0], 1, "figure"))
        chosen: dict[str, Piece] = {}
        for rank in range(max(map(len, lists), default=0)):
            for hits in lists:
                if rank < len(hits) and hits[rank].id not in chosen:
                    length = size([hits[rank].text])
                    if length <= budget or not chosen:
                        chosen[hits[rank].id] = hits[rank]
                        budget -= length
        return list(chosen.values())


def gist(piece: Piece) -> str:
    """What the meaning search sees. A table is its title and its row names: the amounts say nothing about its topic,
    and the search model reads only the first 512 tokens."""
    if piece.kind != "table":
        return piece.text
    return re.sub(r"\s+", " ", re.sub(r"\|[\s$()\d.,%—–-]*(?=\|)|\||---", " ", piece.text))
