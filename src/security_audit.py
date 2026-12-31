"""
Module 4 : Security Audit
Audit automatisé de la sécurité Oracle avec IA
"""

import os
import pandas as pd
import json
from datetime import datetime
from typing import Dict, List
from loguru import logger
import sys
from project_paths import ORACLE_EXPORTS_DIR, resolve_project_path

# Import des modules précédents
from llm_engine import LLMEngine
from rag_setup import OracleRAGSystem

logger.remove()
logger.add(sys.stdout, format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | {message}")


class SecurityAuditor:
    """Auditeur de sécurité Oracle avec IA"""

    USER_BATCH_SIZE = 10
    PRIVILEGE_BATCH_SIZE = 20
    ROLE_BATCH_SIZE = 20
    DANGEROUS_PRIVILEGES = (
        "DBA",
        "SYSDBA",
        "SYSOPER",
        "DROP ANY TABLE",
        "DROP ANY VIEW",
        "ALTER SYSTEM",
        "ALTER DATABASE",
        "GRANT ANY PRIVILEGE",
        "GRANT ANY ROLE",
        "SELECT ANY DICTIONARY",
        "EXECUTE ANY PROCEDURE",
        "CREATE ANY ",
        "EXEMPT ACCESS POLICY",
    )
    DANGEROUS_ROLES = {
        "DBA",
        "RESOURCE",
        "EXP_FULL_DATABASE",
        "IMP_FULL_DATABASE",
        "DATAPUMP_EXP_FULL_DATABASE",
        "DATAPUMP_IMP_FULL_DATABASE",
        "SELECT_CATALOG_ROLE",
        "SCHEDULER_ADMIN",
    }
    DEFAULT_SAMPLE_ACCOUNTS = {"SCOTT", "HR", "SH", "OE", "PM", "BI", "IX"}
    
    def __init__(self, llm=None, rag=None):
        self.llm = llm if llm is not None else LLMEngine()
        self.rag = rag if rag is not None else OracleRAGSystem()
        self.audit_results = {}
        
        logger.info("🔒 Initialisation du Security Auditor")
    
    def audit_full(self, data_dir=None, use_llm=True) -> Dict:
        """
        Audit complet de sécurité
        
        Returns:
            Rapport d'audit complet
        """
        data_dir = resolve_project_path(data_dir or ORACLE_EXPORTS_DIR)
        logger.info("="*60)
        logger.info("🔍 AUDIT DE SÉCURITÉ ORACLE")
        logger.info("="*60)
        
        results = {
            'timestamp': datetime.now().isoformat(),
            'analysis_mode': 'llm_and_rules' if use_llm else 'rules_only',
            'audits': {},
            'score_global': 0,
            'niveau_risque_global': 'inconnu',
            'resume': {}
        }
        
        # 1. Audit des utilisateurs
        logger.info("\n📊 1/4 - Audit des comptes utilisateurs...")
        users_result = self._audit_users(data_dir, use_llm=use_llm)
        results['audits']['users'] = users_result
        
        # 2. Audit des privilèges
        logger.info("\n📊 2/4 - Audit des privilèges système...")
        privs_result = self._audit_privileges(data_dir, use_llm=use_llm)
        results['audits']['privileges'] = privs_result
        
        # 3. Audit des rôles accordés
        logger.info("\n📊 3/4 - Audit des rôles accordés...")
        roles_result = self._audit_roles(data_dir, use_llm=use_llm)
        results['audits']['roles'] = roles_result

        # 4. Audit des profils de mot de passe exportés
        logger.info("\n📊 4/4 - Audit des profils de mot de passe...")
        profiles_result = self._audit_profiles(data_dir, use_llm=use_llm)
        results['audits']['profiles'] = profiles_result
        
        # Calcul du score global
        scores = [
            r.get('score_securite', 0) 
            for r in [users_result, privs_result, roles_result, profiles_result]
            if r and 'score_securite' in r
        ]
        
        if scores:
            results['score_global'] = sum(scores) / len(scores)
            results['niveau_risque_global'] = self._get_risk_level(results['score_global'])
        
        # Résumé
        results['resume'] = self._generate_summary(results)
        
        # Sauvegarder le rapport
        self._save_report(results, data_dir)
        
        self.audit_results = results
        return results
    
    def _audit_users(self, data_dir: str, use_llm=True) -> Dict:
        """Audit des comptes utilisateurs"""
        users_file = f"{data_dir}/security_config_users.csv"
        
        if not os.path.exists(users_file):
            logger.warning(f"⚠️  Fichier {users_file} non trouvé")
            return {'error': 'Fichier users non trouvé'}
        
        # Charger les données
        users_df = pd.read_csv(users_file)
        logger.info(f"   📁 {len(users_df)} utilisateurs à auditer")
        
        # Récupérer le context RAG
        context_docs = self.rag.retrieve_context(
            "risques de sécurité comptes utilisateurs Oracle profils par défaut",
            top_k=3
        )
        context = "\n\n".join([doc['document'] for doc in context_docs])
        
        required_columns = {"USERNAME", "ACCOUNT_STATUS", "PROFILE", "CREATED"}
        missing_columns = required_columns - set(users_df.columns)
        if missing_columns:
            raise ValueError(
                f"Export utilisateurs incomplet : colonnes absentes "
                f"{', '.join(sorted(missing_columns))}."
            )

        users_summary = [
            {
                "USERNAME": str(user["USERNAME"]),
                "ACCOUNT_STATUS": str(user["ACCOUNT_STATUS"]),
                "PROFILE": str(user["PROFILE"]),
                "CREATED": str(user["CREATED"]),
            }
            for _, user in users_df.iterrows()
        ]
        result = (
            self._audit_in_batches(
                "users",
                users_summary,
                self.USER_BATCH_SIZE,
                context,
            )
            if use_llm
            else self._rules_only_result(len(users_summary))
        )
        deterministic_risks = self._user_security_rules(users_summary)
        self._apply_deterministic_risks(result, deterministic_risks)
        logger.success(f"   ✅ {len(users_summary)} utilisateurs audités")
        logger.info(f"   ⚠️  Risques détectés : {len(result['risques'])}")
        return result

    @staticmethod
    def _profile_security_rules(profiles: List[Dict]) -> List[Dict]:
        findings = []
        limits = {}
        for row in profiles:
            profile = str(row.get("PROFILE") or "").strip().upper()
            resource = str(row.get("RESOURCE_NAME") or "").strip().upper()
            value = str(row.get("LIMIT") or "").strip().upper()
            if profile and resource:
                limits.setdefault(profile, {})[resource] = value

        checks = (
            (
                "FAILED_LOGIN_ATTEMPTS",
                lambda value: value in {"UNLIMITED", "NULL"}
                or (value.isdigit() and int(value) > 5),
                "Nombre de tentatives de connexion autorisées trop élevé",
                "haute",
                "Limiter les échecs de connexion à cinq tentatives ou moins.",
            ),
            (
                "PASSWORD_LIFE_TIME",
                lambda value: value == "UNLIMITED"
                or (value.isdigit() and int(value) > 90),
                "Durée de vie du mot de passe sans limite ou trop longue",
                "haute",
                "Définir une durée de vie du mot de passe de 90 jours maximum.",
            ),
            (
                "PASSWORD_VERIFY_FUNCTION",
                lambda value: value in {"", "NULL", "UNLIMITED"},
                "Fonction de vérification du mot de passe absente",
                "haute",
                "Configurer une fonction de vérification de complexité du mot de passe.",
            ),
        )
        for profile, profile_limits in limits.items():
            for resource, is_risky, title, severity, recommendation in checks:
                value = profile_limits.get(resource)
                if value is not None and is_risky(value):
                    findings.append({
                        "titre": f"{title} : {profile}",
                        "severite": severity,
                        "description": (
                            f"Le profil {profile} définit {resource} à {value}."
                        ),
                        "impact": (
                            "Une politique de mot de passe insuffisante augmente "
                            "le risque d'accès non autorisé."
                        ),
                        "recommandation": recommendation,
                        "cible": profile,
                        "source_regle": "limites du profil de mot de passe",
                    })
        return findings
    
    def _audit_privileges(self, data_dir: str, use_llm=True) -> Dict:
        """Audit des privilèges système"""
        privs_file = f"{data_dir}/security_config_privileges.csv"
        
        if not os.path.exists(privs_file):
            logger.warning(f"⚠️  Fichier {privs_file} non trouvé")
            return {'error': 'Fichier privileges non trouvé'}
        
        privs_df = pd.read_csv(privs_file)
        logger.info(f"   📁 {len(privs_df)} privilèges à auditer")
        
        # Context RAG
        context_docs = self.rag.retrieve_context(
            "privilèges dangereux Oracle DROP ANY ALTER SYSTEM moindre privilège",
            top_k=3
        )
        context = "\n\n".join([doc['document'] for doc in context_docs])
        
        required_columns = {"GRANTEE", "PRIVILEGE", "ADMIN_OPTION"}
        missing_columns = required_columns - set(privs_df.columns)
        if missing_columns:
            raise ValueError(
                f"Export privilèges incomplet : colonnes absentes "
                f"{', '.join(sorted(missing_columns))}."
            )

        privs_summary = [
            {
                column: None if pd.isna(value) else value
                for column, value in row.items()
            }
            for row in privs_df.to_dict("records")
        ]
        result = (
            self._audit_in_batches(
                "privileges",
                privs_summary,
                self.PRIVILEGE_BATCH_SIZE,
                context,
            )
            if use_llm
            else self._rules_only_result(len(privs_summary))
        )
        deterministic_risks = self._privilege_security_rules(privs_summary)
        self._apply_deterministic_risks(result, deterministic_risks)
        logger.success(f"   ✅ {len(privs_summary)} privilèges audités")
        logger.info(f"   ⚠️  Risques détectés : {len(result['risques'])}")
        return result

    def _audit_roles(self, data_dir: str, use_llm=True) -> Dict:
        """Audit des rôles accordés aux utilisateurs."""
        roles_file = os.path.join(data_dir, "user_roles.csv")
        if not os.path.exists(roles_file):
            logger.warning(f"⚠️  Fichier {roles_file} non trouvé")
            return {"error": "Fichier user_roles non trouvé"}

        roles_df = pd.read_csv(roles_file)
        required_columns = {
            "GRANTEE",
            "GRANTED_ROLE",
            "ADMIN_OPTION",
            "DEFAULT_ROLE",
        }
        missing_columns = required_columns - set(roles_df.columns)
        if missing_columns:
            raise ValueError(
                "Export des rôles incomplet : colonnes absentes "
                + ", ".join(sorted(missing_columns))
            )

        roles = [
            {
                column: None if pd.isna(value) else str(value)
                for column, value in row.items()
            }
            for row in roles_df.to_dict("records")
        ]
        context_docs = self.rag.retrieve_context(
            "rôles Oracle DBA RESOURCE ADMIN_OPTION moindres privilèges",
            top_k=3,
        )
        context = "\n\n".join(doc["document"] for doc in context_docs)
        result = (
            self._audit_in_batches(
                "roles",
                roles,
                self.ROLE_BATCH_SIZE,
                context,
            )
            if use_llm
            else self._rules_only_result(len(roles))
        )
        self._apply_deterministic_risks(
            result,
            self._role_security_rules(roles),
        )
        logger.success(f"   ✅ {len(roles)} attributions de rôles auditées")
        return result

    def _audit_in_batches(
        self,
        config_type: str,
        records: List[Dict],
        batch_size: int,
        context: str,
    ) -> Dict:
        batches = [
            records[index:index + batch_size]
            for index in range(0, len(records), batch_size)
        ]
        if not batches:
            return {
                "score_securite": 100,
                "niveau_risque": "faible",
                "risques": [],
                "points_positifs": [],
                "nombre_enregistrements_audites": 0,
                "nombre_lots_llm": 0,
            }

        results = []
        for batch_number, batch in enumerate(batches, start=1):
            logger.info(
                f"   🤖 Analyse IA du lot {batch_number}/{len(batches)} "
                f"({len(batch)} éléments)..."
            )
            result = self.llm.assess_security(
                {config_type: batch},
                config_type,
                context=context,
            )
            results.append(result)

        risks = self._unique_items(
            risk for result in results for risk in result["risques"]
        )
        positives = self._unique_items(
            point for result in results for point in result["points_positifs"]
        )
        score = sum(
            result["score_securite"] * len(batch)
            for result, batch in zip(results, batches)
        ) / len(records)
        return {
            "score_securite": score,
            "niveau_risque": self._get_risk_level(score),
            "risques": risks,
            "points_positifs": positives,
            "nombre_enregistrements_audites": len(records),
            "nombre_lots_llm": len(batches),
        }

    def _rules_only_result(self, record_count: int) -> Dict:
        return {
            "score_securite": 100,
            "niveau_risque": "faible",
            "risques": [],
            "points_positifs": [],
            "nombre_enregistrements_audites": record_count,
            "nombre_lots_llm": 0,
        }

    @staticmethod
    def _unique_items(items):
        unique = []
        seen = set()
        for item in items:
            key = json.dumps(item, sort_keys=True, ensure_ascii=False)
            if key not in seen:
                seen.add(key)
                unique.append(item)
        return unique

    @staticmethod
    def _user_security_rules(users: List[Dict]) -> List[Dict]:
        findings = []
        for user in users:
            username = user["USERNAME"].strip().upper()
            status = user["ACCOUNT_STATUS"].strip().upper()
            profile = user["PROFILE"].strip().upper()
            if status != "OPEN":
                continue
            if username in SecurityAuditor.DEFAULT_SAMPLE_ACCOUNTS:
                findings.append({
                    "titre": f"Compte échantillon Oracle actif : {username}",
                    "severite": "haute",
                    "description": (
                        f"Le compte échantillon {username} est ouvert et peut "
                        "constituer un accès inutile."
                    ),
                    "impact": "Un compte inutilisé ou connu augmente la surface d'attaque.",
                    "recommandation": "Verrouiller ou supprimer les comptes échantillons inutilisés.",
                    "cible": username,
                    "source_regle": "compte échantillon ouvert",
                })
            if profile == "DEFAULT":
                findings.append({
                    "titre": f"Profil DEFAULT appliqué à {username}",
                    "severite": "haute",
                    "description": (
                        f"Le compte ouvert {username} utilise le profil DEFAULT, "
                        "dont les limites de mot de passe doivent être vérifiées."
                    ),
                    "impact": "Des règles de mot de passe faibles peuvent faciliter une compromission.",
                    "recommandation": (
                        "Affecter un profil dédié avec limites de connexion et "
                        "politique de mot de passe adaptées."
                    ),
                    "cible": username,
                    "source_regle": "profil DEFAULT sur compte ouvert",
                })
        return findings

    @staticmethod
    def _privilege_security_rules(privileges: List[Dict]) -> List[Dict]:
        findings = []
        for privilege_row in privileges:
            grantee = str(privilege_row.get("GRANTEE") or "").strip().upper()
            privilege = str(privilege_row.get("PRIVILEGE") or "").strip().upper()
            admin_option = str(privilege_row.get("ADMIN_OPTION") or "").strip().upper()
            dangerous = next(
                (
                    pattern
                    for pattern in SecurityAuditor.DANGEROUS_PRIVILEGES
                    if pattern in privilege
                ),
                None,
            )
            if not dangerous and admin_option not in {"YES", "TRUE", "1"}:
                continue

            critical = privilege in {"DBA", "SYSDBA", "SYSOPER"} or (
                "GRANT ANY PRIVILEGE" in privilege
            )
            findings.append({
                "titre": f"Privilège sensible : {privilege or 'inconnu'}",
                "severite": "critique" if critical else "haute",
                "description": (
                    f"{grantee or 'Grantee inconnu'} dispose du privilège "
                    f"{privilege or 'inconnu'}"
                    + (" avec ADMIN_OPTION." if admin_option in {"YES", "TRUE", "1"} else ".")
                ),
                "impact": "Une utilisation abusive peut permettre une escalade de privilèges ou des changements sensibles.",
                "recommandation": (
                    "Vérifier le besoin métier et retirer le privilège ou "
                    "ADMIN_OPTION lorsqu'ils ne sont pas indispensables."
                ),
                "cible": grantee,
                "source_regle": "privilège système sensible",
            })
        return findings

    def _apply_deterministic_risks(self, result: Dict, findings: List[Dict]):
        result["risques"] = self._unique_items(result["risques"] + findings)
        if not findings:
            return

        score_caps = {"critique": 39, "haute": 59, "moyenne": 79}
        cap = min(score_caps.get(item["severite"], 100) for item in findings)
        result["score_securite"] = min(result["score_securite"], cap)
        result["niveau_risque"] = self._get_risk_level(result["score_securite"])
    
    def _audit_profiles(self, data_dir: str, use_llm=True) -> Dict:
        """Audit les limites de mot de passe exportées depuis DBA_PROFILES."""
        profiles_file = os.path.join(data_dir, "security_config_profiles.csv")
        if not os.path.exists(profiles_file):
            logger.warning(f"⚠️  Fichier {profiles_file} non trouvé")
            return {"error": "Fichier security_config_profiles non trouvé"}

        profiles_df = pd.read_csv(profiles_file)
        required_columns = {"PROFILE", "RESOURCE_NAME", "LIMIT"}
        missing_columns = required_columns - set(profiles_df.columns)
        if missing_columns:
            raise ValueError(
                "Export des profils incomplet : colonnes absentes "
                + ", ".join(sorted(missing_columns))
            )
        profile_records = [
            {
                column: None if pd.isna(value) else str(value)
                for column, value in row.items()
            }
            for row in profiles_df.to_dict("records")
        ]
        if not profile_records:
            return {"error": "Aucune limite de mot de passe exportée"}

        context_docs = self.rag.retrieve_context(
            "profils de mot de passe Oracle PASSWORD_LIFE_TIME "
            "FAILED_LOGIN_ATTEMPTS PASSWORD_VERIFY_FUNCTION",
            top_k=2,
        )
        context = "\n\n".join([doc['document'] for doc in context_docs])
        profile_data = json.dumps(profile_records, ensure_ascii=False, indent=2)
        if use_llm:
            result = self.llm.assess_security(
                profile_data,
                "profiles",
                context=context,
            )
            result["nombre_enregistrements_audites"] = len(profile_records)
        else:
            result = self._rules_only_result(len(profile_records))
            self._apply_deterministic_risks(
                result,
                self._profile_security_rules(profile_records),
            )
        if "error" not in result:
            logger.success(
                f"   ✅ {len(profile_records)} limites auditées; "
                f"score : {result.get('score_securite', 'N/A')}/100"
            )
        return result

    @staticmethod
    def _role_security_rules(roles: List[Dict]) -> List[Dict]:
        findings = []
        for role_row in roles:
            grantee = str(role_row.get("GRANTEE") or "").strip().upper()
            role = str(role_row.get("GRANTED_ROLE") or "").strip().upper()
            admin_option = str(role_row.get("ADMIN_OPTION") or "").strip().upper()
            if role not in SecurityAuditor.DANGEROUS_ROLES and admin_option not in {
                "YES",
                "TRUE",
                "1",
            }:
                continue
            critical = role == "DBA"
            findings.append({
                "titre": f"Rôle Oracle sensible accordé : {role or 'inconnu'}",
                "severite": "critique" if critical else "haute",
                "description": (
                    f"{grantee or 'Grantee inconnu'} dispose du rôle "
                    f"{role or 'inconnu'}"
                    + (
                        " avec ADMIN_OPTION."
                        if admin_option in {"YES", "TRUE", "1"}
                        else "."
                    )
                ),
                "impact": (
                    "Ce rôle ou son ADMIN_OPTION peut étendre les privilèges "
                    "au-delà du besoin applicatif."
                ),
                "recommandation": (
                    "Vérifier le besoin métier et retirer le rôle ou "
                    "ADMIN_OPTION non indispensable."
                ),
                "cible": grantee,
                "source_regle": "rôle Oracle sensible ou ADMIN_OPTION",
            })
        return findings
    
    def _get_risk_level(self, score: float) -> str:
        """Détermine le niveau de risque selon le score"""
        if score >= 80:
            return "faible"
        elif score >= 60:
            return "moyen"
        elif score >= 40:
            return "haut"
        else:
            return "critique"
    
    def _generate_summary(self, results: Dict) -> Dict:
        """Génère un résumé de l'audit"""
        all_risks = []
        
        for audit_type, audit_result in results['audits'].items():
            if isinstance(audit_result, dict) and 'risques' in audit_result:
                for risk in audit_result['risques']:
                    risk['source'] = audit_type
                    all_risks.append(risk)
        
        # Trier par sévérité
        severity_order = {'critique': 0, 'haute': 1, 'moyenne': 2, 'faible': 3}
        all_risks.sort(key=lambda x: severity_order.get(x.get('severite', 'faible'), 4))
        
        return {
            'total_risques': len(all_risks),
            'risques_critiques': len([r for r in all_risks if r.get('severite') == 'critique']),
            'risques_hauts': len([r for r in all_risks if r.get('severite') == 'haute']),
            'risques_moyens': len([r for r in all_risks if r.get('severite') == 'moyenne']),
            'top_3_risques': all_risks[:3]
        }
    
    def _save_report(self, results: Dict, output_dir: str):
        """Sauvegarde le rapport d'audit"""
        os.makedirs(f"{output_dir}/reports", exist_ok=True)
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{output_dir}/reports/security_audit_{timestamp}.json"
        
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(results, f, indent=2, ensure_ascii=False)
        
        logger.success(f"💾 Rapport sauvegardé : {filename}")
    
    def print_summary(self):
        """Affiche un résumé visuel de l'audit"""
        if not self.audit_results:
            logger.warning("Aucun audit disponible")
            return
        
        print("\n" + "="*60)
        print("📊 RÉSUMÉ DE L'AUDIT DE SÉCURITÉ")
        print("="*60)
        
        score = self.audit_results.get('score_global', 0)
        niveau = self.audit_results.get('niveau_risque_global', 'inconnu')
        
        # Barre de score colorée
        bar_length = 50
        filled = int((score / 100) * bar_length)
        bar = "█" * filled + "░" * (bar_length - filled)
        
        print(f"\n🎯 Score global de sécurité : {score:.1f}/100")
        print(f"   [{bar}]")
        print(f"   Niveau de risque : {niveau.upper()}")
        
        resume = self.audit_results.get('resume', {})
        print(f"\n📈 Statistiques :")
        print(f"   • Total risques détectés : {resume.get('total_risques', 0)}")
        print(f"   • Risques CRITIQUES : {resume.get('risques_critiques', 0)}")
        print(f"   • Risques HAUTS : {resume.get('risques_hauts', 0)}")
        print(f"   • Risques MOYENS : {resume.get('risques_moyens', 0)}")
        
        # Top 3 risques
        top_risks = resume.get('top_3_risques', [])
        if top_risks:
            print(f"\n⚠️  TOP 3 des risques :")
            for i, risk in enumerate(top_risks, 1):
                severity_emoji = {
                    'critique': '🔴',
                    'haute': '🟠',
                    'moyenne': '🟡',
                    'faible': '🟢'
                }
                emoji = severity_emoji.get(risk.get('severite', 'faible'), '⚪')
                
                print(f"\n   {i}. {emoji} {risk.get('titre', 'N/A')}")
                print(f"      Sévérité : {risk.get('severite', 'N/A')}")
                print(f"      Source : {risk.get('source', 'N/A')}")
                print(f"      Recommandation : {risk.get('recommandation', 'N/A')[:100]}...")
        
        print("\n" + "="*60)


def main():
    """Fonction principale"""
    logger.info("="*60)
    logger.info("MODULE 4 : AUDIT DE SÉCURITÉ AUTOMATISÉ")
    logger.info("="*60)
    
    # Créer l'auditeur
    auditor = SecurityAuditor()
    
    # Lancer l'audit complet
    results = auditor.audit_full()
    
    # Afficher le résumé
    auditor.print_summary()
    
    logger.info("\n✅ MODULE 4 TERMINÉ")
    logger.info("📂 Rapport complet disponible dans data/oracle_exports/reports/")


if __name__ == "__main__":
    main()