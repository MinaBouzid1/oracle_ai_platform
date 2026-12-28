"""Create a manual answer-grading CSV from the relevance holdout questions."""

import csv
import json
import sys
from pathlib import Path

import numpy as np

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from calibrate_relevance import load_off_topic_questions
from evaluate_retrieval import load_questions
from project_paths import DOCUMENTS_DIR
from rag_setup import OracleRAGSystem


def build_passages(documents_dir):
    passages = []
    sources = []
    for filepath in sorted(documents_dir.glob("*.txt")):
        chunks = OracleRAGSystem._split_into_chunks(
            filepath.read_text(encoding="utf-8")
        )
        passages.extend(chunks)
        sources.extend([filepath.name] * len(chunks))
    if not passages:
        raise FileNotFoundError(f"Aucun document .txt dans {documents_dir}")
    return passages, sources


def main():
    questions_path = REPOSITORY_ROOT / "eval" / "questions.jsonl"
    off_topic_path = REPOSITORY_ROOT / "eval" / "off_topic_questions.jsonl"
    calibration_path = (
        REPOSITORY_ROOT / "eval" / "relevance_threshold_results.json"
    )
    output_path = REPOSITORY_ROOT / "eval" / "answer_evaluation_sheet.csv"

    calibration = json.loads(calibration_path.read_text(encoding="utf-8"))
    in_scope = load_questions(questions_path, DOCUMENTS_DIR)
    off_topic = load_off_topic_questions(off_topic_path)
    question_map = {
        question["id"]: (question, "in_scope")
        for question in in_scope
    }
    question_map.update({
        question["id"]: (question, "off_topic")
        for question in off_topic
    })
    holdout_rows = [
        row
        for row in calibration["questions"]
        if row["split"] == "holdout"
    ]
    questions = [
        (question_map[row["id"]][0], question_map[row["id"]][1])
        for row in holdout_rows
    ]

    from sentence_transformers import SentenceTransformer

    passages, passage_sources = build_passages(DOCUMENTS_DIR)
    model = SentenceTransformer(calibration["model"])
    passage_vectors = model.encode(
        [f"passage: {passage}" for passage in passages],
        batch_size=32,
        normalize_embeddings=True,
        show_progress_bar=True,
    )
    query_vectors = model.encode(
        [f"query: {question['question']}" for question, _ in questions],
        batch_size=32,
        normalize_embeddings=True,
        show_progress_bar=True,
    )

    rows = []
    threshold = calibration["threshold"]
    for (question, label), query_vector in zip(questions, query_vectors):
        scores = passage_vectors @ query_vector
        passage_order = np.argsort(-scores, kind="stable")
        selected = []
        seen_sources = set()
        for passage_index in passage_order:
            score = float(scores[passage_index])
            if score < threshold:
                break
            source = passage_sources[int(passage_index)]
            if source not in seen_sources:
                selected.append(
                    (source, score, passages[int(passage_index)])
                )
                seen_sources.add(source)
            if len(selected) == 3:
                break

        rows.append(
            {
                "id": question["id"],
                "split": "holdout",
                "question_type": label,
                "question": question["question"],
                "expected_document": question.get("expected_document", ""),
                "expected_action": (
                    "answer_with_sources" if label == "in_scope" else "abstain"
                ),
                "retrieved_sources": " | ".join(
                    source for source, _, _ in selected
                ),
                "retrieved_cosine_scores": " | ".join(
                    f"{score:.6f}" for _, score, _ in selected
                ),
                "retrieved_context": "\n\n---\n\n".join(
                    passage for _, _, passage in selected
                ),
                "assistant_answer_to_grade": "",
                "correctness_0_2": "",
                "faithfulness_0_2": "",
                "abstention_correct_yes_no": "",
                "grader_notes": "",
            }
        )

    if len(rows) != 30:
        raise ValueError(f"30 holdout questions are required; got {len(rows)}")
    fieldnames = list(rows[0])
    with output_path.open("w", encoding="utf-8-sig", newline="") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Created {len(rows)} manual grading rows: {output_path}")


if __name__ == "__main__":
    main()
