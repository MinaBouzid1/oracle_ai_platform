"""
Module 2 : RAG (Retrieval-Augmented Generation)
Gestion de la base de connaissances vectorielle avec ChromaDB
"""

import hashlib
import os
import re
from loguru import logger
import sys
from typing import List, Dict
from pathlib import Path
from project_paths import DATA_DIR, DOCUMENTS_DIR, resolve_project_path

logger.remove()
logger.add(sys.stdout, format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | {message}")

class OracleRAGSystem:
    """Système RAG pour la plateforme Oracle"""

    MIN_RELEVANCE_SCORE = 0.8404076397418976
    
    def __init__(
        self,
        persist_directory=None,
        client=None,
        collection=None,
        embedding_model=None,
    ):
        """
        Args:
            persist_directory: Répertoire de persistance ChromaDB
        """
        self.persist_directory = str(
            resolve_project_path(persist_directory or DATA_DIR / 'chroma_db')
        )
        self.collection_name = "oracle_knowledge"
        self.embedding_model_name = os.getenv(
            "RAG_EMBEDDING_MODEL",
            "intfloat/multilingual-e5-small",
        )
        self.max_chunk_length = 1000
        self.chunk_overlap = 150
        self.client = client
        self.collection = collection
        self.embedding_model = embedding_model
        self._owns_collection = collection is None
        
        logger.info("🚀 Initialisation du système RAG")
        if self.collection is None:
            self._init_chromadb()
        if self.embedding_model is None:
            self._init_embedding_model()
        if self._owns_collection:
            self._sync_index_if_changed()
    
    def _init_chromadb(self):
        """Initialise ChromaDB"""
        try:
            import chromadb
            from chromadb.config import Settings

            os.makedirs(self.persist_directory, exist_ok=True)
            
            if self.client is None:
                self.client = chromadb.PersistentClient(
                    path=self.persist_directory,
                    settings=Settings(
                        anonymized_telemetry=False,
                        allow_reset=True
                    )
                )
            
            collection_metadata = {
                "description": "Oracle knowledge base",
                "embedding_model": self.embedding_model_name,
                "chunking_version": 2,
            }
            try:
                self.collection = self.client.get_collection(self.collection_name)
                logger.info(f"✅ Collection '{self.collection_name}' chargée")
                logger.info(f"   📊 {self.collection.count()} documents existants")
            except ValueError as error:
                if "does not exist" not in str(error).lower():
                    raise
                self.collection = self.client.create_collection(
                    name=self.collection_name,
                    metadata=collection_metadata,
                )
                logger.info(f"✅ Collection '{self.collection_name}' créée")
                
        except Exception as e:
            logger.error(f"❌ Erreur ChromaDB : {e}")
            raise
    
    def _init_embedding_model(self):
        """Initialise le modèle d'embedding"""
        try:
            from sentence_transformers import SentenceTransformer

            logger.info("📥 Chargement du modèle d'embedding...")
            # Modèle léger et performant
            self.embedding_model = SentenceTransformer(self.embedding_model_name)
            logger.success("✅ Modèle d'embedding chargé")
        except Exception as e:
            logger.error(f"❌ Erreur chargement modèle : {e}")
            raise
    
    def _document_files(self, docs_directory: Path) -> List[Path]:
        if not docs_directory.is_dir():
            raise FileNotFoundError(f"Répertoire de documents absent : {docs_directory}")
        return sorted(docs_directory.glob("*.txt"))

    def _index_signature(self, doc_files: List[Path]) -> str:
        digest = hashlib.sha256()
        digest.update(self.embedding_model_name.encode("utf-8"))
        digest.update(str(self.max_chunk_length).encode("ascii"))
        digest.update(str(self.chunk_overlap).encode("ascii"))
        digest.update(b"chunking-v2")
        for filepath in doc_files:
            digest.update(filepath.name.encode("utf-8"))
            digest.update(filepath.read_bytes())
        return digest.hexdigest()

    def _sync_index_if_changed(self):
        doc_files = self._document_files(DOCUMENTS_DIR)
        signature = self._index_signature(doc_files)
        metadata = self.collection.metadata or {}
        if metadata.get("index_signature") == signature:
            return
        self.load_documents(DOCUMENTS_DIR)

    @staticmethod
    def _chunk_id(source: str, chunk_index: int) -> str:
        key = f"{source}\0{chunk_index}".encode("utf-8")
        return hashlib.sha256(key).hexdigest()

    def load_documents(self, docs_directory=None):
        """
        Charge tous les documents du répertoire dans ChromaDB
        
        Args:
            docs_directory: Répertoire contenant les documents texte
        """
        docs_directory = resolve_project_path(docs_directory or DOCUMENTS_DIR)
        logger.info(f"📚 Chargement des documents depuis {docs_directory}/")

        doc_files = self._document_files(docs_directory)
        if not doc_files:
            logger.warning("⚠️  Aucun fichier .txt trouvé")
        
        documents = []
        metadatas = []
        ids = []
        
        sources = {filepath.name for filepath in doc_files}
        for filepath in doc_files:
            content = filepath.read_text(encoding="utf-8")
            chunks = self._split_into_chunks(
                content,
                max_length=self.max_chunk_length,
                overlap=self.chunk_overlap,
            )

            for chunk_idx, chunk in enumerate(chunks):
                documents.append(chunk)
                metadatas.append({
                    "source": filepath.name,
                    "chunk": chunk_idx,
                    "chunk_index": chunk_idx,
                    "total_chunks": len(chunks),
                })
                ids.append(self._chunk_id(filepath.name, chunk_idx))

            logger.info(f"  ✅ {filepath.name} ({len(chunks)} chunks)")

        if documents:
            logger.info(f"💾 Vectorisation de {len(documents)} chunks...")
            embeddings = self._encode_documents(documents).tolist()
            self.collection.upsert(
                documents=documents,
                embeddings=embeddings,
                metadatas=metadatas,
                ids=ids
            )

        desired_ids = set(ids)
        existing = self.collection.get(include=["metadatas"])
        stale_ids = [
            doc_id
            for doc_id, metadata in zip(
                existing.get("ids", []),
                existing.get("metadatas", []),
            )
            if metadata is None
            or metadata.get("source") not in sources
            or doc_id not in desired_ids
        ]
        if stale_ids:
            self.collection.delete(ids=stale_ids)

        self.collection.modify(metadata={
            "description": "Oracle knowledge base",
            "embedding_model": self.embedding_model_name,
            "chunking_version": 2,
            "index_signature": self._index_signature(doc_files),
        })

        logger.success(f"✅ {len(documents)} chunks synchronisés dans ChromaDB")
        
        return len(documents)
    
    @staticmethod
    def _split_long_paragraph(text: str, max_length: int) -> List[str]:
        segments = []
        current = ""
        sentences = re.split(r"(?<=[.!?])\s+", text.strip())

        for sentence in sentences:
            words = sentence.split()
            if len(sentence) > max_length:
                parts = []
                part = ""
                for word in words:
                    if len(word) > max_length:
                        if part:
                            parts.append(part)
                            part = ""
                        parts.extend(
                            word[index:index + max_length]
                            for index in range(0, len(word), max_length)
                        )
                        continue
                    candidate = f"{part} {word}".strip()
                    if part and len(candidate) > max_length:
                        parts.append(part)
                        part = word
                    else:
                        part = candidate
                if part:
                    parts.append(part)
            else:
                parts = [sentence]

            for part in parts:
                candidate = f"{current} {part}".strip()
                if current and len(candidate) > max_length:
                    segments.append(current)
                    current = part
                else:
                    current = candidate

        if current:
            segments.append(current)
        return segments

    @staticmethod
    def _split_into_chunks(
        text: str,
        max_length: int = 1000,
        overlap: int = 150,
    ) -> List[str]:
        """
        Découpe un texte en chunks de taille maximale
        
        Args:
            text: Texte à découper
            max_length: Taille maximale d'un chunk en caractères
        
        Returns:
            Liste de chunks
        """
        if max_length <= 0 or overlap < 0 or overlap >= max_length:
            raise ValueError("max_length doit être positif et overlap inférieur à max_length")

        sections = []
        current_heading = ""
        current_paragraphs = []
        paragraph_lines = []

        def flush_paragraph():
            if paragraph_lines:
                paragraph = "\n".join(paragraph_lines).strip()
                if paragraph:
                    current_paragraphs.append(paragraph)
                paragraph_lines.clear()

        def flush_section():
            flush_paragraph()
            if current_paragraphs:
                sections.append((current_heading, current_paragraphs.copy()))
                current_paragraphs.clear()

        lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        for line in lines:
            stripped = line.strip()
            markdown_heading = re.match(r"^\s*#{1,6}\s+.+$", line)
            numbered_heading = re.match(
                r"^\s*\d+(?:\.\d+)*[.)]?\s+[A-ZÀ-ÖØ-Þ].{2,}$",
                line,
            )

            if markdown_heading or numbered_heading:
                flush_section()
                current_heading = stripped
            elif re.fullmatch(r"\s*[=-]{3,}\s*", line):
                if len(paragraph_lines) == 1:
                    heading = paragraph_lines.pop().strip()
                    flush_section()
                    current_heading = heading
                else:
                    flush_paragraph()
            elif not stripped:
                flush_paragraph()
            else:
                paragraph_lines.append(line.rstrip())

        flush_section()

        chunks = []
        for heading, paragraphs in sections:
            heading_prefix = f"{heading}\n" if heading else ""
            if len(heading_prefix) >= max_length:
                heading_limit = max(0, max_length // 2 - 1)
                heading_prefix = (
                    f"{heading[:heading_limit]}\n" if heading_limit else ""
                )
            body_limit = max_length - len(heading_prefix)
            current = ""

            for paragraph in paragraphs:
                for segment in OracleRAGSystem._split_long_paragraph(
                    paragraph,
                    body_limit,
                ):
                    candidate = f"{current}\n\n{segment}".strip()
                    if current and len(candidate) > body_limit:
                        chunks.append(f"{heading_prefix}{current}".strip())
                        available_overlap = max(
                            0,
                            body_limit - len(segment) - 2,
                        )
                        overlap_size = min(overlap, available_overlap)
                        overlap_text = current[-overlap_size:] if overlap_size else ""
                        if overlap_text and " " in overlap_text:
                            overlap_text = overlap_text[overlap_text.find(" ") + 1:]
                        current = (
                            f"{overlap_text}\n\n{segment}"
                            if overlap_text
                            else segment
                        )
                    else:
                        current = candidate

            if current:
                chunks.append(f"{heading_prefix}{current}".strip())

        return chunks

    def _encode_documents(self, documents: List[str]):
        if self.embedding_model_name.startswith("intfloat/multilingual-e5"):
            documents = [f"passage: {document}" for document in documents]
        return self.embedding_model.encode(
            documents,
            normalize_embeddings=True,
        )

    def _encode_query(self, query: str):
        if self.embedding_model_name.startswith("intfloat/multilingual-e5"):
            query = f"query: {query}"
        return self.embedding_model.encode(
            [query],
            normalize_embeddings=True,
        )[0]
    
    def retrieve_context(self, query: str, top_k: int = 5) -> List[Dict]:
        """
        Récupère les documents les plus pertinents pour une requête
        
        Args:
            query: Question ou requête de l'utilisateur
            top_k: Nombre de documents à retourner
        
        Returns:
            Liste de dictionnaires {document, metadata, distance}
        """
        if self.collection.count() == 0:
            logger.warning("⚠️  Aucun document dans la base")
            return []
        
        if top_k <= 0:
            raise ValueError("top_k doit être supérieur à zéro")

        query_embedding = self._encode_query(query).tolist()
        
        # Rechercher dans ChromaDB
        results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=min(top_k, self.collection.count())
        )
        
        # Formater les résultats
        context_docs = []
        for i in range(len(results['documents'][0])):
            distance = (
                results['distances'][0][i]
                if 'distances' in results
                else None
            )
            if distance is None:
                continue
            # Normalized embeddings with Chroma's default squared-L2 metric:
            # cosine similarity = 1 - distance / 2.
            relevance_score = 1 - float(distance) / 2
            if relevance_score < self.MIN_RELEVANCE_SCORE:
                continue
            context_docs.append({
                'document': results['documents'][0][i],
                'metadata': results['metadatas'][0][i],
                'distance': distance
            })
        
        logger.info(f"🔍 Trouvé {len(context_docs)} documents pertinents")
        return context_docs

    @staticmethod
    def format_sources(context_docs: List[Dict]) -> List[str]:
        references = set()
        for result in context_docs:
            metadata = result.get("metadata") or {}
            source = metadata.get("source")
            if source:
                chunk = metadata.get("chunk_index", metadata.get("chunk"))
                reference = f"{source} (chunk {chunk + 1})" if chunk is not None else source
                references.add(reference)
        return sorted(references)
    
    def get_stats(self) -> Dict:
        """Retourne les statistiques de la base de connaissances"""
        return {
            'total_documents': self.collection.count(),
            'collection_name': self.collection_name,
            'persist_directory': self.persist_directory
        }
    
    def reset(self):
        """Réinitialise la collection (⚠️  supprime toutes les données)"""
        logger.warning("⚠️  Réinitialisation de la base de connaissances...")
        self.client.delete_collection(self.collection_name)
        self.collection = self.client.create_collection(
            name=self.collection_name,
            metadata={"description": "Oracle knowledge base"}
        )
        logger.info("✅ Collection réinitialisée")


def main():
    """Test du système RAG"""
    logger.info("="*60)
    logger.info("MODULE 2 : RAG & VECTOR DATABASE")
    logger.info("="*60)
    
    # Initialiser le système
    rag = OracleRAGSystem()
    
    # Charger les documents
    num_docs = rag.load_documents('data/documents')
    
    if num_docs == 0:
        logger.error("❌ Aucun document chargé")
        logger.info("📝 Créez des fichiers .txt dans data/documents/")
        return
    
    # Test de recherche
    logger.info("\n" + "="*60)
    logger.info("🧪 TEST DE RECHERCHE")
    logger.info("="*60)
    
    test_queries = [
        "Comment optimiser une requête lente avec des index ?",
        "Quels sont les risques de sécurité dans Oracle ?",
        "Comment détecter une injection SQL ?"
    ]
    
    for query in test_queries:
        logger.info(f"\n❓ Requête : {query}")
        results = rag.retrieve_context(query, top_k=3)
        
        for i, doc in enumerate(results, 1):
            logger.info(f"\n  📄 Résultat {i} (distance: {doc['distance']:.3f})")
            logger.info(f"     Source : {doc['metadata']['source']}")
            logger.info(f"     Extrait : {doc['document'][:150]}...")
    
    # Statistiques
    logger.info("\n" + "="*60)
    logger.info("📊 STATISTIQUES")
    logger.info("="*60)
    stats = rag.get_stats()
    for key, value in stats.items():
        logger.info(f"  {key}: {value}")
    
    logger.info("\n✅ MODULE 2 TERMINÉ")


if __name__ == "__main__":
    main()