"""Compare retrieval quality on the reviewed French question set."""

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List

import numpy as np

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))

from project_paths import DOCUMENTS_DIR
from rag_setup import OracleRAGSystem


BASELINE_MODEL = "all-MiniLM-L6-v2"
DEFAULT_CANDIDATE_MODELS = [
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    "intfloat/multilingual-e5-small",
]


def load_questions(path: Path, documents_dir: Path) -> List[Dict[str, str]]:
    questions = []
    available_documents = {file.name for file in documents_dir.glob("*.txt")}
    with path.open(encoding="utf-8") as questions_file:
        for line_number, line in enumerate(questions_file, start=1):
            if not line.strip():
                continue
            question = json.loads(line)
            for field in ("id", "question", "expected_document"):
                if not isinstance(question.get(field), str) or not question[field]:
                    raise ValueError(
                        f"{path}:{line_number}: champ '{field}' absent ou invalide"
                    )
            if question["expected_document"] not in available_documents:
                raise ValueError(
                    f"{path}:{line_number}: document attendu absent : "
                    f"{question['expected_document']}"
                )
            questions.append(question)

    if len(questions) != 30:
        raise ValueError(f"30 questions sont requises; {len(questions)} trouvées")
    return questions


def legacy_split(text: str, max_length: int = 1000) -> List[str]:
    """Reproduce the paragraph splitter used before the RAG changes."""
    paragraphs = text.split("\n\n")
    chunks = []
    current_chunk = ""
    for paragraph in paragraphs:
        if len(current_chunk) + len(paragraph) < max_length:
            current_chunk += paragraph + "\n\n"
        else:
            if current_chunk:
                chunks.append(current_chunk.strip())
            current_chunk = paragraph + "\n\n"
    if current_chunk:
        chunks.append(current_chunk.strip())
    return chunks if chunks else [text]


def calculate_metrics(
    ranked_documents: List[List[str]],
    expected_documents: List[str],
) -> Dict[str, float]:
    if not ranked_documents or len(ranked_documents) != len(expected_documents):
        raise ValueError("Il faut un classement par document attendu")

    reciprocal_ranks = []
    hits_at_3 = 0
    hits_at_5 = 0
    for ranking, expected in zip(ranked_documents, expected_documents):
        if expected in ranking[:3]:
            hits_at_3 += 1
        if expected in ranking[:5]:
            hits_at_5 += 1
        reciprocal_ranks.append(
            1.0 / (ranking.index(expected) + 1) if expected in ranking else 0.0
        )

    count = len(expected_documents)
    return {
        "hit_at_3": hits_at_3 / count,
        "hit_at_5": hits_at_5 / count,
        "mrr": sum(reciprocal_ranks) / count,
    }


def _read_passages(documents_dir: Path, use_new_chunker: bool):
    passages = []
    sources = []
    for filepath in sorted(documents_dir.glob("*.txt")):
        content = filepath.read_text(encoding="utf-8")
        if use_new_chunker:
            chunks = OracleRAGSystem._split_into_chunks(content)
        else:
            chunks = legacy_split(content)
        passages.extend(chunks)
        sources.extend([filepath.name] * len(chunks))
    if not passages:
        raise FileNotFoundError(f"Aucun document .txt dans {documents_dir}")
    return passages, sources


def evaluate_model(
    model_name: str,
    questions: List[Dict[str, str]],
    documents_dir: Path,
    use_new_chunker: bool,
) -> Dict[str, float]:
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as error:
        raise RuntimeError(
            "L'évaluation requiert sentence-transformers; installez requirements.txt."
        ) from error

    passages, passage_sources = _read_passages(documents_dir, use_new_chunker)
    is_e5 = model_name.startswith("intfloat/multilingual-e5")
    normalize = use_new_chunker
    model = SentenceTransformer(model_name)
    model_passages = (
        [f"passage: {passage}" for passage in passages] if is_e5 else passages
    )
    model_queries = [question["question"] for question in questions]
    if is_e5:
        model_queries = [f"query: {query}" for query in model_queries]

    passage_vectors = model.encode(
        model_passages,
        batch_size=32,
        normalize_embeddings=normalize,
        show_progress_bar=True,
    )
    query_vectors = model.encode(
        model_queries,
        batch_size=32,
        normalize_embeddings=normalize,
        show_progress_bar=True,
    )

    ranked_documents = []
    for query_vector in query_vectors:
        distances = np.sum((passage_vectors - query_vector) ** 2, axis=1)
        chunk_order = np.argsort(distances)
        ranked_sources = []
        seen_sources = set()
        for chunk_index in chunk_order:
            source = passage_sources[int(chunk_index)]
            if source not in seen_sources:
                ranked_sources.append(source)
                seen_sources.add(source)
        ranked_documents.append(ranked_sources)

    return calculate_metrics(
        ranked_documents,
        [question["expected_document"] for question in questions],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--questions",
        type=Path,
        default=REPOSITORY_ROOT / "eval" / "questions.jsonl",
    )
    parser.add_argument("--documents", type=Path, default=DOCUMENTS_DIR)
    parser.add_argument(
        "--candidate-models",
        nargs="+",
        default=DEFAULT_CANDIDATE_MODELS,
        help="Modèles candidats comparés au modèle historique.",
    )
    parser.add_argument(
        "--baseline-only",
        action="store_true",
        help="Mesure uniquement le modèle historique avec le découpage historique.",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    questions = load_questions(args.questions, args.documents)
    results = {
        "baseline": {
            "model": BASELINE_MODEL,
            "chunker": "paragraphes historiques, 1000 caractères",
            "metrics": evaluate_model(
                BASELINE_MODEL, questions, args.documents, use_new_chunker=False
            ),
        },
        "candidates": [],
    }

    for model_name in ([] if args.baseline_only else args.candidate_models):
        metrics = evaluate_model(
            model_name, questions, args.documents, use_new_chunker=True
        )
        results["candidates"].append(
            {
                "model": model_name,
                "chunker": "titres/paragraphes avec chevauchement de 150 caractères",
                "metrics": metrics,
            }
        )
        print(
            f"{model_name}: Hit@3={metrics['hit_at_3']:.3f}, "
            f"Hit@5={metrics['hit_at_5']:.3f}, MRR={metrics['mrr']:.3f}",
            flush=True,
        )

    if not args.baseline_only and not results["candidates"]:
        raise ValueError("Fournissez au moins un modèle candidat")
    if results["candidates"]:
        selected = max(
            results["candidates"],
            key=lambda item: (
                item["metrics"]["mrr"],
                item["metrics"]["hit_at_5"],
                item["metrics"]["hit_at_3"],
            ),
        )
        results["selected_candidate"] = selected["model"]
    results["question_count"] = len(questions)
    serialized = json.dumps(results, ensure_ascii=False, indent=2)
    print(serialized)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
