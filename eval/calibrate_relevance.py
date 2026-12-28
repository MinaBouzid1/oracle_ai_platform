"""Calibrate RAG relevance on a stratified, reproducible French question split."""

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Dict, List

import numpy as np

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))

from project_paths import DOCUMENTS_DIR
from rag_setup import OracleRAGSystem


MODEL_NAME = "intfloat/multilingual-e5-small"
SPLIT_SEED = 42
CALIBRATION_PER_CLASS = 15


def load_off_topic_questions(path: Path) -> List[Dict[str, str]]:
    questions = []
    with path.open(encoding="utf-8") as questions_file:
        for line_number, line in enumerate(questions_file, start=1):
            if not line.strip():
                continue
            question = json.loads(line)
            for field in ("id", "question"):
                if not isinstance(question.get(field), str) or not question[field]:
                    raise ValueError(
                        f"{path}:{line_number}: champ '{field}' absent ou invalide"
                    )
            questions.append(question)
    if len(questions) != 30:
        raise ValueError(f"30 questions hors sujet sont requises; {len(questions)} trouvées")
    return questions


def read_passages(documents_dir: Path):
    passages = []
    for filepath in sorted(documents_dir.glob("*.txt")):
        content = filepath.read_text(encoding="utf-8")
        passages.extend(OracleRAGSystem._split_into_chunks(content))
    if not passages:
        raise FileNotFoundError(f"Aucun document .txt dans {documents_dir}")
    return passages


def choose_threshold(calibration_scores):
    in_scope = [score for score, label in calibration_scores if label == "in_scope"]
    off_topic = [score for score, label in calibration_scores if label == "off_topic"]
    if not in_scope or not off_topic:
        raise ValueError("Le jeu de calibration doit contenir les deux classes")

    unique_scores = sorted({score for score, _ in calibration_scores})
    candidates = [unique_scores[0] - 1e-12]
    candidates.extend(
        (lower + upper) / 2
        for lower, upper in zip(unique_scores, unique_scores[1:])
    )
    candidates.append(unique_scores[-1] + 1e-12)

    def balanced_accuracy(threshold):
        sensitivity = sum(score >= threshold for score in in_scope) / len(in_scope)
        specificity = sum(score < threshold for score in off_topic) / len(off_topic)
        return (sensitivity + specificity) / 2

    return max(candidates, key=lambda threshold: (balanced_accuracy(threshold), threshold))


def summarize(rows, threshold):
    counts = {"true_positive": 0, "false_negative": 0, "true_negative": 0, "false_positive": 0}
    for row in rows:
        actual_in_scope = row["label"] == "in_scope"
        predicted_in_scope = row["score"] >= threshold
        if actual_in_scope and predicted_in_scope:
            counts["true_positive"] += 1
        elif actual_in_scope:
            counts["false_negative"] += 1
        elif predicted_in_scope:
            counts["false_positive"] += 1
        else:
            counts["true_negative"] += 1
    total = len(rows)
    counts["accuracy"] = (
        counts["true_positive"] + counts["true_negative"]
    ) / total
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--in-scope",
        type=Path,
        default=REPOSITORY_ROOT / "eval" / "questions.jsonl",
    )
    parser.add_argument(
        "--off-topic",
        type=Path,
        default=REPOSITORY_ROOT / "eval" / "off_topic_questions.jsonl",
    )
    parser.add_argument("--documents", type=Path, default=DOCUMENTS_DIR)
    parser.add_argument(
        "--output",
        type=Path,
        default=REPOSITORY_ROOT / "eval" / "relevance_threshold_results.json",
    )
    args = parser.parse_args()

    from sentence_transformers import SentenceTransformer
    from evaluate_retrieval import load_questions

    in_scope_questions = load_questions(args.in_scope, args.documents)
    off_topic_questions = load_off_topic_questions(args.off_topic)
    passages = read_passages(args.documents)
    model = SentenceTransformer(MODEL_NAME)

    passage_vectors = model.encode(
        [f"passage: {passage}" for passage in passages],
        batch_size=32,
        normalize_embeddings=True,
        show_progress_bar=True,
    )
    all_questions = [
        (question, "in_scope") for question in in_scope_questions
    ] + [
        (question, "off_topic") for question in off_topic_questions
    ]
    query_vectors = model.encode(
        [f"query: {question['question']}" for question, _ in all_questions],
        batch_size=32,
        normalize_embeddings=True,
        show_progress_bar=True,
    )
    scores = np.max(query_vectors @ passage_vectors.T, axis=1)

    rng = random.Random(SPLIT_SEED)
    in_scope_rows = [
        {"id": question["id"], "question": question["question"], "label": label}
        for question, label in all_questions
        if label == "in_scope"
    ]
    off_topic_rows = [
        {"id": question["id"], "question": question["question"], "label": label}
        for question, label in all_questions
        if label == "off_topic"
    ]
    rng.shuffle(in_scope_rows)
    rng.shuffle(off_topic_rows)
    calibration_ids = {
        row["id"]
        for row in (
            in_scope_rows[:CALIBRATION_PER_CLASS]
            + off_topic_rows[:CALIBRATION_PER_CLASS]
        )
    }

    rows = []
    for (question, label), score in zip(all_questions, scores):
        rows.append(
            {
                "id": question["id"],
                "question": question["question"],
                "label": label,
                "score": float(score),
                "split": (
                    "calibration"
                    if question["id"] in calibration_ids
                    else "holdout"
                ),
                "expected_document": question.get("expected_document"),
            }
        )

    calibration_scores = [
        (row["score"], row["label"])
        for row in rows
        if row["split"] == "calibration"
    ]
    threshold = choose_threshold(calibration_scores)
    calibration_metrics = summarize(
        [row for row in rows if row["split"] == "calibration"],
        threshold,
    )
    holdout_metrics = summarize(
        [row for row in rows if row["split"] == "holdout"],
        threshold,
    )
    results = {
        "model": MODEL_NAME,
        "corpus_documents": len(list(args.documents.glob("*.txt"))),
        "passage_chunks": len(passages),
        "score_definition": "maximum cosine similarity to a normalized passage embedding",
        "split_seed": SPLIT_SEED,
        "calibration_questions_per_class": CALIBRATION_PER_CLASS,
        "threshold_selection_metric": (
            "maximize balanced accuracy; ties prefer the higher threshold"
        ),
        "threshold": threshold,
        "calibration": calibration_metrics,
        "holdout": holdout_metrics,
        "questions": rows,
    }
    serialized = json.dumps(results, ensure_ascii=False, indent=2)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(serialized + "\n", encoding="utf-8")
    print(
        f"Threshold={threshold:.6f}; "
        f"calibration accuracy={calibration_metrics['accuracy']:.3f}; "
        f"holdout accuracy={holdout_metrics['accuracy']:.3f}; "
        f"holdout TP={holdout_metrics['true_positive']}, "
        f"FN={holdout_metrics['false_negative']}, "
        f"TN={holdout_metrics['true_negative']}, "
        f"FP={holdout_metrics['false_positive']}"
    )
    print(f"Résultats détaillés : {args.output}")


if __name__ == "__main__":
    main()
