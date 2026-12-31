"""
Module 3 : LLM Engine
Interface centralisée pour tous les appels LLM du projet
Supporte Claude, OpenAI, Groq et Ollama
"""

import os
import yaml
import json
from typing import Dict, List, Optional, Any
from dotenv import load_dotenv
from loguru import logger
import sys
import time
import re
import math
from project_paths import DATA_DIR, resolve_project_path

logger.remove()
logger.add(sys.stdout, format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | {message}")

load_dotenv()


class LLMEngine:
    """Moteur LLM unifié pour la plateforme Oracle"""
    
    def __init__(self, prompts_file=None, client=None):
        """
        Args:
            prompts_file: Chemin vers le fichier YAML de prompts
        """
        self.provider = os.getenv('LLM_PROVIDER', 'groq').lower()
        self.prompts = self._load_prompts(
            resolve_project_path(prompts_file or DATA_DIR / 'prompts.yaml')
        )
        self.client = client
        self.model = None
        self.initialization_error = None
        self.max_retries = 3
        self.retry_delay = 2
        
        logger.info(f"🚀 Initialisation LLM Engine (provider: {self.provider})")
        if self.client is None:
            self._init_client()
    
    def _load_prompts(self, prompts_file: str) -> Dict:
        """Charge le fichier de prompts YAML"""
        try:
            with open(prompts_file, 'r', encoding='utf-8') as f:
                prompts = yaml.safe_load(f)
            logger.success(f"✅ Prompts chargés depuis {prompts_file}")
            return prompts
        except Exception as e:
            logger.error(f"❌ Erreur chargement prompts : {e}")
            return {}
    
    def _init_client(self):
        """Initialise le client LLM selon le provider"""
        try:
            if self.provider == 'claude':
                from anthropic import Anthropic
                api_key = os.getenv('ANTHROPIC_API_KEY')
                if not api_key:
                    raise ValueError("ANTHROPIC_API_KEY non définie dans .env")
                self.client = Anthropic(api_key=api_key)
                self.model = "claude-3-haiku-20240307"
                logger.success("✅ Client Claude initialisé")
                
            elif self.provider == 'openai':
                from openai import OpenAI
                api_key = os.getenv('OPENAI_API_KEY')
                if not api_key:
                    raise ValueError("OPENAI_API_KEY non définie dans .env")
                self.client = OpenAI(api_key=api_key)
                self.model = "gpt-3.5-turbo"
                logger.success("✅ Client OpenAI initialisé")
                
            elif self.provider == 'groq':
                from groq import Groq
                api_key = os.getenv('GROQ_API_KEY')
                if not api_key:
                    raise ValueError("GROQ_API_KEY non définie dans .env")
                self.client = Groq(api_key=api_key)
                self.model = os.getenv('GROQ_MODEL', 'llama-3.1-8b-instant')
                logger.success(f"✅ Client Groq initialisé (modèle: {self.model})")
                
            elif self.provider == 'ollama':
                self.model = os.getenv('OLLAMA_MODEL', 'llama2')
                logger.info(
                    f"Client Ollama configuré (modèle: {self.model}); "
                    "la connexion sera vérifiée lors d'une génération."
                )
            else:
                raise ValueError(f"Provider inconnu : {self.provider}")
                
        except Exception as e:
            logger.error(f"❌ Erreur initialisation client : {e}")
            self.initialization_error = str(e)
    
    def generate(
        self, 
        prompt_key: str, 
        variables: Optional[Dict] = None,
        context: Optional[str] = None,
        temperature: float = 0.3,
        max_tokens: int = 2000,
        json_mode: bool = False,
    ) -> str:
        """
        Génère une réponse LLM à partir d'un prompt template
        
        Args:
            prompt_key: Clé du prompt dans prompts.yaml (ex: "security.analyze_users")
            variables: Variables à injecter dans le template
            context: Context RAG additionnel
            temperature: Créativité (0=déterministe, 1=créatif)
            max_tokens: Longueur max de la réponse
        
        Returns:
            Réponse du LLM (str)
        """
        variables = variables or {}

        if self.initialization_error:
            raise RuntimeError(
                f"Le fournisseur LLM n'est pas configuré : "
                f"{self.initialization_error}"
            )
        
        # Récupérer le prompt template
        prompt_config = self._get_prompt_config(prompt_key)
        if not prompt_config:
            raise ValueError(f"Prompt '{prompt_key}' non trouvé dans prompts.yaml")
        
        # Construire les messages
        system_prompt = prompt_config.get('system', '')
        if json_mode:
            system_prompt += (
                "\n\nReturn exactly one valid JSON object. Do not include "
                "Markdown fences, explanations, or text before or after it."
            )
        user_prompt = prompt_config['user']
        
        # Injecter les variables
        if context:
            variables['context'] = context
        
        user_prompt = self._inject_variables(user_prompt, variables)
        
        logger.info(f"🤖 Génération avec prompt: {prompt_key}")
        logger.debug(f"   Variables: {list(variables.keys())}")
        
        # Appel avec retry
        for attempt in range(self.max_retries):
            try:
                response = self._call_llm(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    json_mode=json_mode,
                )
                if not isinstance(response, str) or not response.strip():
                    raise ValueError("Le fournisseur LLM a retourné une réponse vide.")
                logger.success(f"✅ Réponse générée ({len(response)} chars)")
                return response
                
            except Exception as e:
                status_code = getattr(e, "status_code", None)
                error_code = getattr(e, "code", None)
                if not isinstance(error_code, str):
                    error_code = None
                if (
                    isinstance(status_code, int)
                    and 400 <= status_code < 500
                    and status_code not in {429}
                ):
                    if status_code == 401:
                        message = (
                            "Authentification refusée par le fournisseur LLM. "
                            "Vérifiez la clé API configurée."
                        )
                    elif status_code == 404:
                        message = (
                            f"Le modèle LLM '{self.model}' n'est pas disponible "
                            f"pour le fournisseur '{self.provider}'. Vérifiez le "
                            "nom exact du modèle dans la configuration."
                        )
                    elif status_code == 400 and json_mode:
                        message = (
                            f"Le fournisseur '{self.provider}' a refusé le mode "
                            f"JSON pour le modèle '{self.model}'. Choisissez un "
                            "modèle qui prend en charge les réponses JSON."
                        )
                    else:
                        message = (
                            f"Le fournisseur LLM a refusé la requête "
                            f"(HTTP {status_code}). Vérifiez la configuration."
                        )
                    raise RuntimeError(message) from e

                logger.warning(
                    f"⚠️  Tentative {attempt + 1}/{self.max_retries} échouée "
                    f"(HTTP {status_code or 'n/a'}, "
                    f"{error_code or type(e).__name__})"
                )
                if attempt < self.max_retries - 1:
                    time.sleep(self.retry_delay * (2 ** attempt))
                else:
                    logger.error(f"❌ Échec après {self.max_retries} tentatives")
                    error_name = type(e).__name__.lower()
                    if "authentication" in error_name:
                        raise RuntimeError(
                            "Authentification refusée par le fournisseur LLM. "
                            "Vérifiez la clé API configurée."
                        ) from e
                    if status_code == 429:
                        raise RuntimeError(
                            f"Le fournisseur '{self.provider}' a limité la "
                            "requête (HTTP 429). Vérifiez le quota et la limite "
                            "de requêtes, puis réessayez."
                        ) from e
                    if isinstance(status_code, int) and status_code >= 500:
                        raise RuntimeError(
                            f"Le fournisseur '{self.provider}' est temporairement "
                            f"indisponible (HTTP {status_code}). Réessayez plus tard."
                        ) from e
                    if "timeout" in error_name or "connection" in error_name:
                        raise RuntimeError(
                            f"Impossible de joindre le fournisseur "
                            f"'{self.provider}' (délai réseau ou connexion)."
                        ) from e
                    raise RuntimeError(
                        f"Erreur du fournisseur '{self.provider}' "
                        f"({type(e).__name__}"
                        + (f", HTTP {status_code}" if status_code else "")
                        + (f", code {error_code}" if error_code else "")
                        + "). Consultez le journal pour le diagnostic."
                    ) from e
    
    def _call_llm(
        self, 
        system_prompt: str, 
        user_prompt: str,
        temperature: float,
        max_tokens: int,
        json_mode: bool = False,
    ) -> str:
        """Appel réel au LLM selon le provider"""
        
        if self.provider == 'claude':
            response = self.client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                temperature=temperature,
                system=system_prompt,
                messages=[
                    {"role": "user", "content": user_prompt}
                ]
            )
            return response.content[0].text
        
        elif self.provider == 'openai':
            messages = []
            if system_prompt:
                messages.append({"role": "system", "content": system_prompt})
            messages.append({"role": "user", "content": user_prompt})
            
            request_options = {}
            if json_mode:
                request_options["response_format"] = {"type": "json_object"}
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                **request_options,
            )
            return response.choices[0].message.content
        
        elif self.provider == 'groq':
            messages = []
            if system_prompt:
                messages.append({"role": "system", "content": system_prompt})
            messages.append({"role": "user", "content": user_prompt})
            
            request_options = {}
            if json_mode:
                request_options["response_format"] = {"type": "json_object"}
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                **request_options,
            )
            return response.choices[0].message.content
        
        elif self.provider == 'ollama':
            import requests
            
            # Construire le prompt combiné pour Ollama
            full_prompt = f"{system_prompt}\n\n{user_prompt}" if system_prompt else user_prompt
            
            response = requests.post(
                'http://localhost:11434/api/generate',
                json={
                    "model": self.model,
                    "prompt": full_prompt,
                    "stream": False,
                    **({"format": "json"} if json_mode else {}),
                    "options": {
                        "temperature": temperature,
                        "num_predict": max_tokens
                    }
                },
                timeout=120
            )
            response.raise_for_status()
            return response.json()['response']
    
    def _get_prompt_config(self, prompt_key: str) -> Optional[Dict]:
        """Récupère la config d'un prompt (ex: "security.analyze_users")"""
        parts = prompt_key.split('.')
        config = self.prompts
        
        for part in parts:
            if isinstance(config, dict) and part in config:
                config = config[part]
            else:
                return None
        
        return config if isinstance(config, dict) and 'user' in config else None
    
    def _inject_variables(self, template: str, variables: Dict) -> str:
        """Injecte les variables dans un template"""
        result = template
        for key, value in variables.items():
            placeholder = f"{{{key}}}"
            if placeholder in result:
                result = result.replace(placeholder, str(value))
        return result
    
    def _parse_json_response(self, response: str) -> Dict:
        """Parse un objet JSON, même entouré de texte ou de fences Markdown."""
        candidate = response.strip()
        decoder = json.JSONDecoder()
        candidates = [candidate]
        candidates.extend(
            match.group(1).strip()
            for match in re.finditer(
                r"```(?:json)?\s*(.*?)\s*```",
                candidate,
                flags=re.IGNORECASE | re.DOTALL,
            )
        )

        for text in candidates:
            try:
                result = json.loads(text)
            except json.JSONDecodeError:
                result = None
            if isinstance(result, dict):
                return result

            for json_start, character in enumerate(text):
                if character != "{":
                    continue
                try:
                    result, _ = decoder.raw_decode(text[json_start:])
                except json.JSONDecodeError:
                    continue
                if isinstance(result, dict):
                    return result

        raise ValueError(
            "La réponse du LLM ne contient pas d'objet JSON valide."
        )

    @staticmethod
    def _validate_security_response(result: Dict, config_type: str) -> Dict:
        result.setdefault("points_positifs", [])
        required = ("score_securite", "niveau_risque", "risques", "points_positifs")
        missing = [field for field in required if field not in result]
        if missing:
            raise ValueError(
                f"Réponse de sécurité invalide ({config_type}) : "
                f"champs absents {', '.join(missing)}."
            )

        score = result["score_securite"]
        if (
            isinstance(score, bool)
            or not isinstance(score, (int, float))
            or not math.isfinite(score)
            or not 0 <= score <= 100
        ):
            raise ValueError(
                f"Réponse de sécurité invalide ({config_type}) : "
                "score_securite doit être un nombre entre 0 et 100."
            )
        if not isinstance(result["niveau_risque"], str) or result[
            "niveau_risque"
        ] not in {"critique", "haut", "moyen", "faible"}:
            raise ValueError(
                f"Réponse de sécurité invalide ({config_type}) : "
                "niveau_risque inconnu."
            )
        if not isinstance(result["risques"], list) or not all(
            isinstance(risk, dict) for risk in result["risques"]
        ):
            raise ValueError(
                f"Réponse de sécurité invalide ({config_type}) : "
                "risques doit être une liste d'objets."
            )
        if not isinstance(result["points_positifs"], list) or not all(
            isinstance(point, str) for point in result["points_positifs"]
        ):
            raise ValueError(
                f"Réponse de sécurité invalide ({config_type}) : "
                "points_positifs doit être une liste de textes."
            )

        required_risk_fields = ("titre", "severite", "description", "recommandation")
        allowed_severities = {"critique", "haute", "moyenne", "faible"}
        for index, risk in enumerate(result["risques"]):
            for field in required_risk_fields:
                if not isinstance(risk.get(field), str) or not risk[field].strip():
                    raise ValueError(
                        f"Réponse de sécurité invalide ({config_type}) : "
                        f"risques[{index}].{field} est absent ou invalide."
                    )
            if risk["severite"] not in allowed_severities:
                raise ValueError(
                    f"Réponse de sécurité invalide ({config_type}) : "
                    f"risques[{index}].severite inconnue."
                )
        return result

    @staticmethod
    def _validate_query_response(result: Dict) -> Dict:
        if not isinstance(result.get("resume"), str) or not result["resume"].strip():
            raise ValueError("Réponse d'optimisation invalide : resume absent.")
        expensive_points = result.get("points_couteux")
        if not isinstance(expensive_points, list) or not all(
            isinstance(point, dict) for point in expensive_points
        ):
            raise ValueError(
                "Réponse d'optimisation invalide : points_couteux doit être une liste."
            )
        for index, point in enumerate(expensive_points):
            if not all(
                isinstance(point.get(field), str)
                for field in ("operation", "cout", "explication")
            ):
                raise ValueError(
                    f"Réponse d'optimisation invalide : "
                    f"points_couteux[{index}] incomplet."
                )
        optimisations = result.get("optimisations")
        if not isinstance(optimisations, list) or not all(
            isinstance(item, dict) for item in optimisations
        ):
            raise ValueError(
                "Réponse d'optimisation invalide : optimisations doit être une liste."
            )
        required_fields = (
            "titre",
            "priorite",
            "description",
            "implementation",
            "gain_estime",
        )
        allowed_priorities = {"haute", "moyenne", "faible"}
        for index, item in enumerate(optimisations):
            for field in required_fields:
                if not isinstance(item.get(field), str):
                    raise ValueError(
                        f"Réponse d'optimisation invalide : "
                        f"optimisations[{index}].{field} doit être un texte."
                    )
            if item["priorite"] not in allowed_priorities:
                raise ValueError(
                    f"Réponse d'optimisation invalide : "
                    f"optimisations[{index}].priorite inconnue."
                )
        if not isinstance(result.get("metriques_cibles"), dict):
            raise ValueError(
                "Réponse d'optimisation invalide : metriques_cibles absent."
            )
        return result

    @staticmethod
    def _validate_anomaly_response(result: Dict) -> Dict:
        if not isinstance(result.get("classification"), str) or result[
            "classification"
        ] not in {"normal", "suspect", "critique"}:
            raise ValueError("Réponse d'anomalie invalide : classification inconnue.")
        confidence = result.get("confiance")
        severity = result.get("severite")
        if (
            isinstance(confidence, bool)
            or not isinstance(confidence, (int, float))
            or not math.isfinite(confidence)
            or not 0 <= confidence <= 100
        ):
            raise ValueError("Réponse d'anomalie invalide : confiance hors limites.")
        if (
            isinstance(severity, bool)
            or not isinstance(severity, int)
            or not 1 <= severity <= 10
        ):
            raise ValueError("Réponse d'anomalie invalide : severite hors limites.")
        if not isinstance(result.get("justification"), str):
            raise ValueError("Réponse d'anomalie invalide : justification absente.")
        if result.get("type_anomalie") is not None and not isinstance(
            result["type_anomalie"], str
        ):
            raise ValueError("Réponse d'anomalie invalide : type_anomalie invalide.")
        if not isinstance(result.get("actions_recommandees"), list) or not all(
            isinstance(action, str) for action in result["actions_recommandees"]
        ):
            raise ValueError(
                "Réponse d'anomalie invalide : actions_recommandees doit être une liste."
            )
        return result

    @staticmethod
    def _validate_backup_response(result: Dict) -> Dict:
        string_fields = (
            "strategie_recommandee",
            "type_backup",
            "retention",
            "stockage",
            "script_rman",
            "cout_estime",
            "justification",
        )
        missing = [
            field
            for field in string_fields
            if not isinstance(result.get(field), str)
        ]
        if missing:
            raise ValueError(
                f"Réponse de sauvegarde invalide : champs absents ou non textuels "
                f"{', '.join(missing)}."
            )
        frequencies = result.get("frequence")
        frequency_fields = ("complete", "incrementale", "archive_logs")
        if not isinstance(frequencies, dict) or any(
            not isinstance(frequencies.get(field), str)
            for field in frequency_fields
        ):
            raise ValueError(
                "Réponse de sauvegarde invalide : frequence incomplète."
            )
        return result
    
    def _extract_number(self, text: str, field: str) -> Optional[int]:
        """Extrait un nombre d'un champ JSON malformé"""
        pattern = rf'"{field}"\s*:\s*(\d+)'
        match = re.search(pattern, text)
        return int(match.group(1)) if match else None

    def _extract_string(self, text: str, field: str) -> Optional[str]:
        """Extrait une string d'un champ JSON malformé"""
        pattern = rf'"{field}"\s*:\s*"([^"]+)"'
        match = re.search(pattern, text)
        return match.group(1) if match else None
    
    # ========================================================================
    # MÉTHODES SPÉCIALISÉES PAR MODULE
    # ========================================================================
    
    def analyze_query(self, sql_text: str, plan: str, metrics: Dict, context: str = "") -> Dict:
        """
        MODULE 5 : Analyse une requête SQL et propose des optimisations
        
        Returns:
            Dict avec structure JSON de optimization.explain_slow_query
        """
        variables = {
            'sql_text': sql_text,
            'execution_plan': plan,
            'executions': metrics.get('EXECUTIONS', 'N/A'),
            'elapsed_time': metrics.get('ELAPSED_TIME', 'N/A'),
            'cpu_time': metrics.get('CPU_TIME', 'N/A'),
            'buffer_gets': metrics.get('BUFFER_GETS', 'N/A'),
            'disk_reads': metrics.get('DISK_READS', 'N/A'),
            'rows_processed': metrics.get('ROWS_PROCESSED', 'N/A')
        }
        
        response = self.generate(
            'optimization.explain_slow_query',
            variables=variables,
            context=context,
            temperature=0.2,
            json_mode=True,
        )
        
        return self._validate_query_response(self._parse_json_response(response))
    
    def assess_security(self, config_data: Dict, config_type: str, context: str = "") -> Dict:
        """
        MODULE 4 : Évalue la sécurité d'une configuration Oracle
        
        Args:
            config_data: Données de config (users, privileges, profiles)
            config_type: Type ("users", "privileges", "profiles")
            context: Context RAG additionnel
        
        Returns:
            Dict avec structure JSON de security.analyze_*
        """
        prompt_key = f"security.analyze_{config_type}"
        
        # Formatter les données pour le prompt
        if isinstance(config_data, dict):
            data_str = json.dumps(config_data, indent=2)
        else:
            data_str = str(config_data)
        
        data_variable = (
            "profile_data"
            if config_type == "profiles"
            else f"{config_type}_data"
        )
        variables = {data_variable: data_str}
        
        for attempt in range(2):
            request_context = context
            if attempt:
                correction = (
                    "FORMAT CORRECTION: The previous response failed schema "
                    "validation. Return one JSON object with all required "
                    "top-level fields: score_securite (number from 0 to 100), "
                    "niveau_risque (critique, haut, moyen, or faible), "
                    "risques (array of risk objects), and points_positifs "
                    "(array of strings; use [] if there are none). Do not omit "
                    "fields and do not add prose."
                )
                request_context = "\n\n".join(
                    part for part in (context, correction) if part
                )

            response = self.generate(
                prompt_key,
                variables=variables,
                context=request_context,
                temperature=0.1,
                json_mode=True,
            )
            try:
                result = self._parse_json_response(response)
                return self._validate_security_response(result, config_type)
            except ValueError:
                if attempt:
                    raise
                logger.warning(
                    "La réponse d'audit de sécurité est invalide; "
                    "nouvelle génération avec le schéma requis."
                )
    
    def detect_anomaly(self, log_entry: Dict, historical_context: str = "", rag_context: str = "") -> Dict:
        """
        MODULE 6 : Détecte si un log d'audit est anormal
        
        Returns:
            Dict avec structure JSON de anomaly.classify_log
        """
        variables = {
            'timestamp': log_entry.get('TIMESTAMP', ''),
            'username': log_entry.get('USERNAME', ''),
            'action': log_entry.get('ACTION', ''),
            'object_name': log_entry.get('OBJECT_NAME', ''),
            'returncode': log_entry.get('RETURNCODE', ''),
            'client_id': log_entry.get('CLIENT_ID', ''),
            'os_username': log_entry.get('OS_USERNAME', ''),
            'terminal': log_entry.get('TERMINAL', ''),
            'context': historical_context or "Aucun historique disponible"
        }
        
        response = self.generate(
            'anomaly.classify_log',
            variables=variables,
            context=rag_context,
            temperature=0.1,
            json_mode=True,
        )
        
        return self._validate_anomaly_response(
            self._parse_json_response(response)
        )
    
    def recommend_backup(self, requirements: Dict, context: str = "") -> Dict:
        """
        MODULE 7 : Recommande une stratégie de sauvegarde
        
        Args:
            requirements: Dict avec rpo, rto, db_size, criticality, budget
        
        Returns:
            Dict avec structure JSON de backup.recommend_strategy
        """
        response = self.generate(
            'backup.recommend_strategy',
            variables=requirements,
            context=context,
            temperature=0.2,
            json_mode=True,
        )
        
        return self._validate_backup_response(
            self._parse_json_response(response)
        )
    
    def guide_recovery(self, scenario: str, details: Dict, context: str = "") -> str:
        """
        MODULE 8 : Guide une procédure de récupération
        
        Args:
            scenario: "complete_restore", "point_in_time", "table_recovery"
            details: Détails du scénario
        
        Returns:
            Playbook de récupération (str)
        """
        prompt_key = f"recovery.{scenario}"
        
        response = self.generate(
            prompt_key,
            variables=details,
            context=context,
            temperature=0.1
        )
        
        return response
    
    def chat(self, user_question: str, chat_history: List[Dict], context: str = "") -> str:
        """
        MODULE 9 : Chatbot conversationnel
        
        Args:
            user_question: Question de l'utilisateur
            chat_history: Historique [{role: user/assistant, content: ...}]
            context: Context RAG pertinent
        
        Returns:
            Réponse du chatbot
        """
        if not context.strip():
            return "Je ne sais pas : le contexte documentaire ne suffit pas pour répondre."

        # Formatter l'historique
        history_str = ""
        for msg in chat_history[-5:]:  # Garder seulement les 5 derniers messages
            role = "Utilisateur" if msg['role'] == 'user' else "Assistant"
            history_str += f"{role}: {msg['content']}\n\n"
        
        variables = {
            'chat_history': history_str or "Nouvelle conversation",
            'user_question': user_question
        }
        
        response = self.generate(
            'chatbot.general',
            variables=variables,
            context=context,
            temperature=0.5  # Plus créatif pour le chat
        )
        
        return response


def main():
    """Test du LLM Engine"""
    logger.info("="*60)
    logger.info("MODULE 3 : LLM ENGINE & PROMPT ENGINEERING")
    logger.info("="*60)
    
    # Initialiser le moteur
    engine = LLMEngine()
    
    # Test 1 : Test simple
    logger.info("\n🧪 TEST 1 : Génération simple")
    try:
        response = engine.generate('llm.test')
        logger.info(f"✅ Réponse : {response}")
    except Exception as e:
        logger.error(f"❌ Erreur : {e}")
    
    # Test 2 : Analyse de sécurité
    logger.info("\n🧪 TEST 2 : Analyse de sécurité")
    test_users = {
        'users': [
            {
                'USERNAME': 'ADMIN_TEST',
                'ACCOUNT_STATUS': 'OPEN',
                'PROFILE': 'DEFAULT',
                'CREATED': '2020-01-15'
            }
        ]
    }
    
    try:
        result = engine.assess_security(test_users, 'users')
        logger.info(f"✅ Score sécurité : {result.get('score_securite', 'N/A')}")
        logger.info(f"   Niveau risque : {result.get('niveau_risque', 'N/A')}")
        if 'risques' in result:
            logger.info(f"   Risques détectés : {len(result['risques'])}")
    except Exception as e:
        logger.error(f"❌ Erreur : {e}")
    
    # Test 3 : Détection d'anomalie
    logger.info("\n🧪 TEST 3 : Détection d'anomalie")
    test_log = {
        'TIMESTAMP': '2024-01-15 03:45:22',
        'USERNAME': 'APP_USER',
        'ACTION': 'SELECT',
        'OBJECT_NAME': "EMPLOYEES WHERE 1=1 OR '1'='1",
        'RETURNCODE': 0,
        'CLIENT_ID': '192.168.1.50',
        'OS_USERNAME': 'hacker',
        'TERMINAL': 'UNKNOWN'
    }
    
    try:
        result = engine.detect_anomaly(test_log)
        logger.info(f"✅ Classification : {result.get('classification', 'N/A')}")
        logger.info(f"   Type anomalie : {result.get('type_anomalie', 'N/A')}")
        logger.info(f"   Confiance : {result.get('confiance', 'N/A')}%")
    except Exception as e:
        logger.error(f"❌ Erreur : {e}")
    
    logger.info("\n✅ MODULE 3 TERMINÉ")
    logger.info("💡 Le LLM Engine est prêt à être utilisé par les autres modules")


if __name__ == "__main__":
    main()