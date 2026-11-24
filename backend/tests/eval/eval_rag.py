import json
from pathlib import Path
import time
import pytest
from backend.app.domain.document_chunk.document_chunk import DocumentChunk
from backend.app.domain.household.household import Household
from backend.app.domain.import_batch.import_batch import ImportBatch
from backend.app.domain.shared.enums import SourceType
from backend.app.domain.source_item.source_item import SourceItem
from backend.app.infrastructure.ai.embeddings.mock_embeddings import MockEmbeddingAdapter
from backend.app.infrastructure.ai.retrieval.hybrid_retriever import HybridRetriever
from backend.app.infrastructure.ai.retrieval.text_retriever import SqlTextRetriever
from backend.app.infrastructure.ai.retrieval.vector_repository import SqlVectorRepository
from backend.app.infrastructure.persistence.database import Database
from backend.app.infrastructure.persistence.sql_household_repository import SqlHouseholdRepository
from backend.app.infrastructure.persistence.sql_import_batch_repository import SqlImportBatchRepository
from backend.app.infrastructure.persistence.sql_source_item_repository import SqlSourceItemRepository
from backend.tests.async_helper import run_sync


def load_dataset():
    path = Path(__file__).resolve().parent.parent.parent.parent / "docs" / "evaluation" / "dataset.json"
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def test_evaluate_rag_retrieval_metrics():
    dataset = load_dataset()
    corpus = dataset["retrieval_corpus"]
    queries = [q for q in dataset["rag_queries"] if q["relevant_chunk_ids"]]

    # Setup in-memory DB and repositories
    db = Database(db_path=":memory:")
    db.create_tables()

    household_repo = SqlHouseholdRepository(db)
    batch_repo = SqlImportBatchRepository(db)
    source_repo = SqlSourceItemRepository(db)
    vector_repo = SqlVectorRepository(db)
    text_retriever = SqlTextRetriever(db)
    embedding_provider = MockEmbeddingAdapter(dimension=1536)

    hybrid_retriever = HybridRetriever(
        embedding_provider=embedding_provider,
        vector_repo=vector_repo,
        text_retriever=text_retriever,
    )

    household = Household.create(name="Hogar Eval", creator_user_id="eval-user")
    household_repo.save(household)

    batch = ImportBatch.create(household.id, SourceType.WHATSAPP_TEXT, "eval_chat.txt")
    batch_repo.save(batch)

    # Index corpus
    chunk_objs = []
    chunk_mapping = {}
    for idx, item in enumerate(corpus):
        source = SourceItem(
            id=f"src-{idx}",
            household_id=household.id,
            import_batch_id=batch.id,
            source_type=SourceType.WHATSAPP_TEXT,
            original_text=item["content"],
            sender=item["metadata"].get("sender"),
        )
        source_repo.save_all([source])

        chunk = DocumentChunk(
            id=item["chunk_id"],
            household_id=household.id,
            source_item_id=source.id,
            content=item["content"],
            chunk_index=0,
            metadata=item["metadata"],
        )
        chunk_objs.append(chunk)
        chunk_mapping[chunk.id] = chunk

    # Generate embeddings and store
    embs = run_sync(embedding_provider.embed([c.content for c in chunk_objs]))
    vector_repo.save_embeddings(
        household_id=household.id,
        chunks=chunk_objs,
        embeddings=embs,
        model_name="mock-embeddings-1536",
        model_version="1",
    )

    # Metrics evaluation: Text, Vector, Hybrid
    def evaluate_retriever_pipeline(mode: str):
        total_recall_at_1 = 0.0
        total_recall_at_3 = 0.0
        total_recall_at_5 = 0.0
        total_mrr = 0.0
        total_latency_ms = 0.0

        for q in queries:
            question = q["question"]
            relevant_ids = set(q["relevant_chunk_ids"])

            t0 = time.perf_counter()
            if mode == "text":
                results = text_retriever.search_text(household.id, question, top_k=5)
                retrieved_ids = [r.chunk_id for r in results]
            elif mode == "vector":
                q_emb = run_sync(embedding_provider.embed([question]))[0]
                results = vector_repo.search_similar(household.id, q_emb, top_k=5)
                retrieved_ids = [r.chunk_id for r in results]
            else:  # hybrid
                results = run_sync(hybrid_retriever.retrieve(household.id, question, top_k=5))
                retrieved_ids = [r.chunk_id for r in results]
            latency = (time.perf_counter() - t0) * 1000
            total_latency_ms += latency

            # Recall@1
            top1 = set(retrieved_ids[:1])
            recall_1 = len(top1.intersection(relevant_ids)) / len(relevant_ids) if relevant_ids else 1.0
            total_recall_at_1 += recall_1

            # Recall@3
            top3 = set(retrieved_ids[:3])
            recall_3 = len(top3.intersection(relevant_ids)) / len(relevant_ids) if relevant_ids else 1.0
            total_recall_at_3 += recall_3

            # Recall@5
            top5 = set(retrieved_ids[:5])
            recall_5 = len(top5.intersection(relevant_ids)) / len(relevant_ids) if relevant_ids else 1.0
            total_recall_at_5 += recall_5

            # MRR
            first_rank = 0
            for rank, cid in enumerate(retrieved_ids, 1):
                if cid in relevant_ids:
                    first_rank = rank
                    break
            reciprocal_rank = (1.0 / first_rank) if first_rank > 0 else 0.0
            total_mrr += reciprocal_rank

        n = len(queries)
        return {
            "mode": mode,
            "recall@1": total_recall_at_1 / n,
            "recall@3": total_recall_at_3 / n,
            "recall@5": total_recall_at_5 / n,
            "mrr": total_mrr / n,
            "avg_latency_ms": total_latency_ms / n,
        }

    metrics_text = evaluate_retriever_pipeline("text")
    metrics_vector = evaluate_retriever_pipeline("vector")
    metrics_hybrid = evaluate_retriever_pipeline("hybrid")

    # Assertions for academic benchmarks
    assert metrics_hybrid["mrr"] >= 0.75, f"Expected Hybrid MRR >= 0.75, got {metrics_hybrid['mrr']}"
    assert metrics_hybrid["recall@3"] >= 0.70, f"Expected Hybrid Recall@3 >= 0.70, got {metrics_hybrid['recall@3']}"
    assert metrics_hybrid["recall@5"] >= 0.85, f"Expected Hybrid Recall@5 >= 0.85, got {metrics_hybrid['recall@5']}"
    assert metrics_hybrid["mrr"] >= metrics_text["mrr"], "Hybrid MRR should be >= Text MRR"

    print(json.dumps({
        "metrics_text": metrics_text,
        "metrics_vector": metrics_vector,
        "metrics_hybrid": metrics_hybrid,
    }))
