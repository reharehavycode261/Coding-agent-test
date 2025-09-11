"""Service de réception et traitement des webhooks Monday.com."""

import hashlib
import hmac
import json
from typing import Dict, Any, Optional
from datetime import datetime

from models.schemas import TaskRequest, WebhookPayload
from tools.monday_tool import MondayTool
from graph.workflow_graph import run_workflow
from utils.logger import get_logger
from config.settings import get_settings
from admin.backend.database import get_db_connection

logger = get_logger(__name__)


class WebhookService:
    """Service de gestion des webhooks Monday.com."""
    
    def __init__(self):
        self.settings = get_settings()
        self.monday_tool = MondayTool()
        
    async def process_webhook(self, payload: Dict[str, Any], signature: Optional[str] = None) -> Dict[str, Any]:
        """Traite un webhook reçu de Monday.com."""
        logger.info("📨 Réception d'un webhook Monday.com")
        
        # 1. Sauvegarder le webhook en base
        webhook_id = await self._save_webhook_event(payload, signature)
        
        try:
            # 2. Valider la signature si fournie
            if signature and not self._validate_signature(payload, signature):
                logger.warning("❌ Signature webhook invalide")
                await self._update_webhook_status(webhook_id, 'failed', 'Signature invalide')
                return {
                    "success": False,
                    "error": "Signature webhook invalide",
                    "status_code": 401
                }
            
            # 3. Parser le payload
            webhook_data = WebhookPayload(**payload)
            
            # 4. Vérifier si c'est un challenge de validation
            if webhook_data.challenge:
                logger.info("✅ Challenge webhook reçu")
                await self._update_webhook_status(webhook_id, 'processed')
                return {
                    "success": True,
                    "challenge": webhook_data.challenge,
                    "status_code": 200
                }
            
            # 5. Traiter l'événement
            if not webhook_data.event:
                logger.warning("⚠️ Webhook sans événement")
                await self._update_webhook_status(webhook_id, 'ignored', 'Aucun événement')
                return {
                    "success": False,
                    "error": "Aucun événement dans le webhook",
                    "status_code": 400
                }
            
            # 6. Extraire les informations de la tâche
            task_info = self.monday_tool.parse_monday_webhook(payload)
            
            if not task_info:
                logger.info("ℹ️ Webhook ignoré - pas pertinent pour notre workflow")
                await self._update_webhook_status(webhook_id, 'ignored', 'Pas pertinent')
                return {
                    "success": True,
                    "message": "Webhook ignoré",
                    "status_code": 200
                }
            
            # 7. Créer une requête de tâche
            task_request = await self._create_task_request(task_info)
            
            if not task_request:
                logger.warning("❌ Impossible de créer la requête de tâche")
                await self._update_webhook_status(webhook_id, 'failed', 'Impossible de créer la requête')
                return {
                    "success": False,
                    "error": "Impossible de créer la requête de tâche",
                    "status_code": 400
                }
            
            # 8. Sauvegarder la tâche en base
            task_id = await self._save_task(task_request)
            
            # 9. Sauvegarder le run en base
            run_id = await self._save_task_run(task_id, task_request)
            
            # 9.1 Mettre la tâche en 'processing' (idempotent)
            await self._update_task_status(task_id, "processing")
            
            # 10. Mettre à jour le webhook avec la tâche liée
            await self._update_webhook_status(webhook_id, 'processed', related_task_id=task_id)
            
            # 11. Lancer le workflow asynchrone
            logger.info(f"🚀 Lancement du workflow pour la tâche: {task_request.title}")
            
            try:
                workflow_result = await run_workflow(task_request)
                logger.info(f"✅ Workflow terminé - Succès: {workflow_result['success']}")
                
                # Mettre à jour le statut de la tâche selon le résultat
                if workflow_result.get('success'):
                    await self._update_task_status(task_id, "completed")
                else:
                    await self._update_task_status(task_id, "failed")
                
                return {
                    "success": True,
                    "message": "Workflow lancé avec succès",
                    "task_id": task_request.task_id,
                    "workflow_result": workflow_result,
                    "status_code": 200
                }
                
            except Exception as wf_err:
                err_msg = str(wf_err)
                logger.error(f"❌ Erreur lors de l'exécution du workflow: {err_msg}")
                
                # Mettre à jour le statut de la tâche en échec
                await self._update_task_status(task_id, "failed")
                
                if "Invalid status transition" in err_msg:
                    logger.warning(f"⚠️ Transition de statut idempotente ignorée: {err_msg}")
                    return {
                        "success": True,
                        "message": "Workflow lancé avec avertissement (transition identique ignorée)",
                        "task_id": task_request.task_id,
                        "warning": err_msg,
                        "status_code": 200
                    }
                
                # Relancer l'exception pour le gestionnaire global
                raise
            
        except Exception as e:
            error_msg = f"Erreur lors du traitement du webhook: {str(e)}"
            logger.error(error_msg, exc_info=True)
            
            # Gestion spéciale pour les transitions de statut identiques
            if "Invalid status transition" in str(e):
                logger.warning(f"⚠️ Transition de statut identique détectée (webhook traité quand même): {str(e)}")
                await self._update_webhook_status(webhook_id, 'processed')
                return {
                    "success": True,
                    "message": "Webhook traité (transition de statut identique ignorée)",
                    "warning": str(e),
                    "status_code": 200
                }
            
            await self._update_webhook_status(webhook_id, 'failed', error_msg)
            
            return {
                "success": False,
                "error": error_msg,
                "status_code": 500
            }
    
    def _validate_signature(self, payload: Dict[str, Any], signature: str) -> bool:
        """Valide la signature du webhook Monday.com."""
        
        try:
            # Monday.com utilise HMAC-SHA256
            payload_bytes = json.dumps(payload, sort_keys=True).encode('utf-8')
            
            expected_signature = hmac.new(
                self.settings.webhook_secret.encode('utf-8'),
                payload_bytes,
                hashlib.sha256
            ).hexdigest()
            
            # Comparer en toute sécurité
            return hmac.compare_digest(signature, expected_signature)
            
        except Exception as e:
            logger.error(f"Erreur lors de la validation de signature: {e}")
            return False
    
    async def _save_webhook_event(self, payload: Dict[str, Any], signature: Optional[str] = None) -> int:
        """Sauvegarde le webhook en base de données."""
        try:
            conn = await get_db_connection()
            logger.debug("Connexion DB établie pour sauvegarde webhook")
            
            result = await conn.fetchrow("""
                INSERT INTO webhook_events (source, event_type, payload, signature, processed, processing_status)
                VALUES ($1, $2, $3, $4, $5, $6)
                RETURNING webhook_events_id
            """, 
                'monday',
                payload.get('event', {}).get('type'),
                json.dumps(payload),
                signature,
                False,
                'pending'
            )
            return result['webhook_events_id']
        except Exception as e:
            logger.error(f"❌ Erreur sauvegarde webhook en base: {e}")
            # Retourner un ID temporaire pour continuer le traitement
            return -1
        finally:
            if 'conn' in locals():
                await conn.close()
    
    async def _save_task(self, task_request: TaskRequest) -> int:
        """Sauvegarde la tâche en base de données."""
        try:
            conn = await get_db_connection()
            logger.debug("Connexion DB établie pour sauvegarde tâche")
            
            result = await conn.fetchrow("""
                INSERT INTO tasks (
                    monday_item_id, monday_board_id, title, description, priority,
                    repository_url, repository_name, default_branch, internal_status
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
                RETURNING tasks_id
            """,
                int(task_request.task_id),
                None,
                task_request.title,
                task_request.description,
                task_request.priority.value,
                task_request.repository_url or '',
                None,
                task_request.base_branch,
                'pending'  # Statut initial
            )
            return result['tasks_id']
        except Exception as e:
            logger.error(f"❌ Erreur sauvegarde tâche en base: {e}")
            raise
        finally:
            if 'conn' in locals():
                await conn.close()
    
    async def _save_task_run(self, task_id: int, task_request: TaskRequest) -> int:
        """Sauvegarde le run en base de données."""
        try:
            conn = await get_db_connection()
            
            result = await conn.fetchrow("""
                INSERT INTO task_runs (
                    task_id, status, git_branch_name, ai_provider
                ) VALUES ($1, $2, $3, $4)
                RETURNING tasks_runs_id
            """,
                task_id,
                'started',  # Statut 'started' au lieu de 'pending'
                task_request.git_branch,
                'claude'
            )
            return result['tasks_runs_id']
        except Exception as e:
            logger.error(f"❌ Erreur sauvegarde run en base: {e}")
            # Retourner un ID temporaire au lieu de faire échouer
            return -1
        finally:
            if 'conn' in locals():
                await conn.close()
    
    async def _update_task_status(self, task_db_id: int, new_status: str):
        """Met à jour le statut d'une tâche de manière idempotente."""
        try:
            conn = await get_db_connection()
            
            # Vérifier le statut actuel
            row = await conn.fetchrow("SELECT internal_status FROM tasks WHERE tasks_id=$1", task_db_id)
            
            if row and row["internal_status"] != new_status:
                await conn.execute(
                    "UPDATE tasks SET internal_status=$1, updated_at=NOW() WHERE tasks_id=$2",
                    new_status, task_db_id
                )
                logger.info(f"📊 Statut tâche {task_db_id} mis à jour: {row['internal_status']} → {new_status}")
            else:
                logger.debug(f"📊 Statut identique pour tâche {task_db_id}: {new_status}")
                # C'est normal - ne pas lever d'exception
                
        except Exception as e:
            logger.error(f"❌ Erreur mise à jour statut tâche {task_db_id}: {e}")
            # Ne pas relancer l'exception pour éviter de faire échouer le traitement
        finally:
            if 'conn' in locals():
                await conn.close()

    async def _update_webhook_status(self, webhook_id: int, status: str, error_message: Optional[str] = None, related_task_id: Optional[int] = None):
        """Met à jour le statut du webhook."""
        try:
            conn = await get_db_connection()
            
            await conn.execute("""
                UPDATE webhook_events 
                SET processing_status = $1, 
                    error_message = $2, 
                    related_task_id = $3,
                    processed = $4,
                    processed_at = CASE WHEN $4 THEN NOW() ELSE processed_at END
                WHERE webhook_events_id = $5
            """, status, error_message, related_task_id, status == 'processed', webhook_id)
            
        except Exception as e:
            logger.error(f"❌ Erreur mise à jour webhook {webhook_id}: {e}")
        finally:
            if 'conn' in locals():
                await conn.close()

    async def _create_task_request(self, task_info: Dict[str, Any]) -> Optional[TaskRequest]:
        """Crée une requête de tâche à partir des informations Monday."""
        
        try:
            # Récupérer les détails complets de l'item depuis Monday
            item_details = await self.monday_tool._arun(
                action="get_item_info",
                item_id=task_info["task_id"]
            )
            
            # Fallback local si l'API Monday ne retourne rien
            if not item_details.get("success"):
                logger.error(f"Impossible de récupérer les détails de l'item {task_info['task_id']}")
                title = task_info.get("title") or f"Tâche {task_info['task_id']}"
                description = "Aucune description fournie"
                git_branch = self._generate_branch_name(title)
                repository_url = getattr(self.settings, "default_repo_url", "") or ""
                priority = task_info.get("priority", "medium")
                assignee = None
                task_request = TaskRequest(
                    task_id=task_info["task_id"],
                    title=title,
                    description=description,
                    git_branch=git_branch,
                    repository_url=repository_url,
                    priority=priority,
                    assignee=assignee,
                    created_at=datetime.now()
                )
                logger.info(f"📋 Tâche fallback créée: {task_request.title} (Branche: {task_request.git_branch})")
                return task_request
            
            item_data = item_details["item"]
            
            # Extraire les informations nécessaires
            title = item_data.get("name", task_info.get("title", "Tâche sans titre"))
            
            # Rechercher la description dans les colonnes
            description = self._extract_column_value(item_data, "description", "text")
            if not description:
                description = "Aucune description provided"
            
            # Rechercher la branche Git
            git_branch = self._extract_column_value(item_data, "branche_git", "text")
            if not git_branch:
                git_branch = self._generate_branch_name(title)
            
            # Autres informations
            assignee = self._extract_column_value(item_data, "personne", "name")
            priority = self._extract_column_value(item_data, "priorite", "text", "medium")
            repository_url = self._extract_column_value(item_data, "repo_url", "text") or getattr(self.settings, "default_repo_url", "") or ""
            
            # Créer la requête de tâche
            task_request = TaskRequest(
                task_id=task_info["task_id"],
                title=title,
                description=description,
                git_branch=git_branch,
                repository_url=repository_url,
                priority=priority,
                assignee=assignee,
                created_at=datetime.now()
            )
            
            logger.info(f"📋 Tâche créée: {task_request.title} (Branche: {task_request.git_branch})")
            return task_request
            
        except Exception as e:
            logger.error(f"Erreur lors de la création de la requête de tâche: {e}")
            return None
    
    def _extract_column_value(self, item_data: Dict[str, Any], column_name: str, 
                            value_type: str = "text", default: Any = None) -> Any:
        """Extrait une valeur de colonne Monday.com."""
        
        try:
            column_values = item_data.get("column_values", [])
            
            for column in column_values:
                if (column.get("id", "").lower() == column_name.lower() or 
                    column_name.lower() in column.get("id", "").lower()):
                    
                    if value_type == "text":
                        return column.get("text", default)
                    elif value_type == "value":
                        return column.get("value", default)
                    elif value_type == "name":
                        value = column.get("value")
                        if value and isinstance(value, dict):
                            return value.get("name", default)
                        return default
            
            return default
            
        except Exception as e:
            logger.warning(f"Erreur extraction colonne {column_name}: {e}")
            return default
    
    def _generate_branch_name(self, title: str) -> str:
        """Génère un nom de branche Git à partir du titre de la tâche."""
        
        import re
        
        clean_title = re.sub(r'[^\w\s-]', '', title.lower())
        clean_title = re.sub(r'\s+', '-', clean_title.strip())
        
        if len(clean_title) > 50:
            clean_title = clean_title[:50].rstrip('-')
        
        branch_name = f"feature/{clean_title}"
        timestamp = datetime.now().strftime("%m%d")
        branch_name += f"-{timestamp}"
        
        return branch_name
    
    async def handle_task_completion(self, task_id: str, result: Dict[str, Any]) -> Dict[str, Any]:
        """Gère la completion d'une tâche."""
        
        try:
            success = result.get("success", False)
            pr_url = result.get("pr_url")
            
            if success and pr_url:
                update_result = await self.monday_tool._arun(
                    action="complete_task",
                    item_id=task_id,
                    pr_url=pr_url
                )
            else:
                status = "Bloqué" if not success else "À vérifier"
                
                error_summary = ""
                if result.get("error_summary"):
                    error_summary = " | ".join(result["error_summary"][:3])
                
                comment = f"""❌ **Implémentation automatique échouée**
                
Erreurs rencontrées: {error_summary}

Intervention manuelle requise."""
                
                status_result = await self.monday_tool._arun(
                    action="update_item_status",
                    item_id=task_id,
                    status=status
                )
                
                comment_result = await self.monday_tool._arun(
                    action="add_comment",
                    item_id=task_id,
                    comment=comment
                )
                
                update_result = {
                    "success": status_result.get("success", False) and comment_result.get("success", False)
                }
            
            return update_result
            
        except Exception as e:
            logger.error(f"Erreur lors de la gestion de completion: {e}")
            return {"success": False, "error": str(e)}

    async def cleanup_stuck_tasks(self):
        """Nettoie les tâches restées en processing trop longtemps."""
        try:
            conn = await get_db_connection()
            
            result = await conn.execute("""
                UPDATE tasks 
                SET internal_status = 'failed',
                    updated_at = NOW()
                WHERE internal_status = 'processing' 
                AND updated_at < NOW() - INTERVAL '1 hour'
            """)
            
            logger.info(f"🧹 Tâches bloquées nettoyées: {result}")
            
        except Exception as e:
            logger.error(f"❌ Erreur lors du cleanup des tâches: {e}")
        finally:
            if 'conn' in locals():
                await conn.close()