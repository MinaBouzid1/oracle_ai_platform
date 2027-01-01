"""Compare dense, BM25, and reciprocal-rank-fused retrieval on French questions."""

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Dict, List

import numpy as np
from rank_bm25 import BM25Okapi

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from evaluate_retrieval import calculate_metrics, load_questions, _read_passages
from project_paths import DOCUMENTS_DIR


MODEL_NAME = "intfloat/multilingual-e5-small"
RRF_K = 60


def tokenize_french(text: str) -> List[str]:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return re.findall(r"[^\W_]+", normalized, flags=re.UNICODE)


def source_ranking(chunk_order, passage_sources):
    ranked_sources = []
    seen_sources = set()
    for chunk_index in chunk_order:
        source = passage_sources[int(chunk_index)]
        if source not in seen_sources:
            ranked_sources.append(source)
            seen_sources.add(source)
    return ranked_sources


def reciprocal_rank_fusion(dense_order, sparse_order):
    dense_ranks = {
        int(chunk_index): rank
        for rank, chunk_index in enumerate(dense_order, start=1)
    }
    sparse_ranks = {
        int(chunk_index): rank
        for rank, chunk_index in enumerate(sparse_order, start=1)
    }
    fused_scores = {
        chunk_index: (
            1 / (RRF_K + dense_ranks[chunk_index])
            + 1 / (RRF_K + sparse_ranks[chunk_index])
        )
        for chunk_index in dense_ranks
    }
    return sorted(
        fused_scores,
        key=lambda chunk_index: (-fused_scores[chunk_index], chunk_index),
    )


def is_non_regressive(baseline, candidate):
    metric_names = ("hit_at_3", "hit_at_5", "mrr")
    return all(
        candidate[name] >= baseline[name]
        for name in metric_names
    ) and any(
        candidate[name] > baseline[name]
        for name in metric_names
    )


def evaluate(model_name, questions, documents_dir):
    from sentence_transformers import SentenceTransformer

    passages, passage_sources = _read_passages(documents_dir, use_new_chunker=True)
    model = SentenceTransformer(model_name)
    passage_vectors = model.encode(
        [f"passage: {passage}" for passage in passages],
        batch_size=32,
        normalize_embeddings=True,
        show_progress_bar=True,
    )
    query_vectors = model.encode(
        [f"query: {question['question']}" for question in questions],
        batch_size=32,
        normalize_embeddings=True,
        show_progress_bar=True,
    )
    bm25 = BM25Okapi([tokenize_french(passage) for passage in passages])

    dense_rankings = []
    sparse_rankings = []
    hybrid_rankings = []
    for question, query_vector in zip(questions, query_vectors):
        distances = np.sum((passage_vectors - query_vector) ** 2, axis=1)
        dense_order = np.argsort(distances)
        sparse_scores = bm25.get_scores(tokenize_french(question["question"]))
        sparse_order = np.argsort(-sparse_scores, kind="stable")
        hybrid_order = reciprocal_rank_fusion(dense_order, sparse_order)
        dense_rankings.append(source_ranking(dense_order, passage_sources))
        sparse_rankings.append(source_ranking(sparse_order, passage_sources))
        hybrid_rankings.append(source_ranking(hybrid_order, passage_sources))

    expected = [question["expected_document"] for question in questions]
    return {
        "dense": calculate_metrics(dense_rankings, expected),
        "bm25": calculate_metrics(sparse_rankings, expected),
        "hybrid_rrf": calculate_metrics(hybrid_rankings, expected),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--questions",
        type=Path,
        default=REPOSITORY_ROOT / "eval" / "questions.jsonl",
    )
    parser.add_argument("--documents", type=Path, default=DOCUMENTS_DIR)
    parser.add_argument("--model", default=MODEL_NAME)
    parser.add_argument(
        "--output",
        type=Path,
        default=REPOSITORY_ROOT / "eval" / "hybrid_results.json",
    )
    args = parser.parse_args()

    questions = load_questions(args.questions, args.documents)
    metrics = evaluate(args.model, questions, args.documents)
    hybrid_is_helpful = is_non_regressive(
        metrics["dense"],
        metrics["hybrid_rrf"],
    )
    results: Dict[str, object] = {
        "model": args.model,
        "question_count": len(questions),
        "rrf_k": RRF_K,
        "tokenizer": "Unicode word tokens, NFKC-normalized and case-folded",
        "selection_policy": (
            "Retain hybrid only if none of Hit@3, Hit@5, or MRR regresses "
            "and at least one improves"
        ),
        "hybrid_retained_in_product": hybrid_is_helpful,
        "metrics": metrics,
    }
    serialized = json.dumps(results, ensure_ascii=False, indent=2)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(serialized + "\n", encoding="utf-8")
    for variant, values in metrics.items():
        print(
            f"{variant}: Hit@3={values['hit_at_3']:.3f}, "
            f"Hit@5={values['hit_at_5']:.3f}, MRR={values['mrr']:.3f}"
        )
    print(f"Hybrid retained in product: {hybrid_is_helpful}")
    print(f"Résultats détaillés : {args.output}")


if __name__ == "__main__":
    main()
