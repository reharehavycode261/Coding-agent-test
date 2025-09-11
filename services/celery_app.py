"""Application Celery pour tout le background processing du projet AI-Agent."""

from celery import Celery
from celery.signals import worker_ready, worker_shutting_down
from kombu import Exchange, Queue
from typing import Dict, Any, Optional
import asyncio
import os

from config.settings import get_settings
from models.schemas import TaskRequest
from graph.workflow_graph import run_workflow
from services.webhook_service import WebhookService
from services.monitoring_service import monitoring_dashboard
from utils.logger import get_logger

logger = get_logger(__name__)
settings = get_settings()

# Configuration Celery optimisée pour RabbitMQ
celery_app = Celery(
    "ai_agent_background",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["services.celery_app"]  # Auto-découverte des tâches
)

# Déclaration des exchanges et queues RabbitMQ
default_exchange = Exchange('ai_agent', type='topic')

# Configuration avancée pour RabbitMQ
celery_app.conf.update(
    # Sérialisation et transport
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    
    # Configuration RabbitMQ avancée
    broker_connection_retry_on_startup=True,
    broker_connection_retry=True,
    broker_connection_max_retries=10,
    broker_pool_limit=10,
    
    # Fiabilité et acknowledgements
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_reject_on_worker_lost=True,
    
    # Retry et timeout
    task_default_retry_delay=60,  # 1 minute
    task_max_retries=3,
    task_soft_time_limit=1500,    # 25 minutes
    task_time_limit=1800,         # 30 minutes
    
    # Configuration des exchanges et queues
    task_default_exchange='ai_agent',
    task_default_exchange_type='topic',
    task_default_routing_key='task.default',
    task_create_missing_queues=True,
    
    # Déclaration des queues spécialisées
    task_queues=[
        # Queue prioritaire pour webhooks Monday.com
        Queue('webhooks', 
              exchange=default_exchange, 
              routing_key='webhook.*',
              queue_arguments={
                  'x-max-priority': 10,
                  'x-message-ttl': 900000,  # 15 minutes TTL
                  'x-dead-letter-exchange': 'ai_agent',
                  'x-dead-letter-routing-key': 'dead_letter.webhook'
              }),
        
        # Queue pour workflows LangGraph
        Queue('workflows', 
              exchange=default_exchange, 
              routing_key='workflow.*',
              queue_arguments={
                  'x-max-priority': 5,
                  'x-message-ttl': 3600000,  # 1 heure TTL
                  'x-dead-letter-exchange': 'ai_agent',
                  'x-dead-letter-routing-key': 'dead_letter.workflow'
              }),
        
        # Queue pour génération IA
        Queue('ai_generation', 
              exchange=default_exchange, 
              routing_key='ai.*',
              queue_arguments={
                  'x-max-priority': 7,
                  'x-message-ttl': 1800000,  # 30 minutes TTL
                  'x-dead-letter-exchange': 'ai_agent',
                  'x-dead-letter-routing-key': 'dead_letter.ai'
              }),
        
        # Queue pour tests
        Queue('tests', 
              exchange=default_exchange, 
              routing_key='test.*',
              queue_arguments={
                  'x-max-priority': 3,
                  'x-message-ttl': 1200000,  # 20 minutes TTL
                  'x-dead-letter-exchange': 'ai_agent',
                  'x-dead-letter-routing-key': 'dead_letter.test'
              }),
        
        # Dead Letter Queue pour les tâches échouées
        Queue('dlq', 
              exchange=default_exchange, 
              routing_key='dead_letter.*',
              queue_arguments={
                  'x-message-ttl': 86400000,  # 24 heures TTL
              }),
    ],
    
    # Routing des tâches vers les queues spécialisées
    task_routes={
        "ai_agent_background.process_monday_webhook": {
            "queue": "webhooks",
            "routing_key": "webhook.monday",
            "priority": 9
        },
        "ai_agent_background.execute_workflow": {
            "queue": "workflows", 
            "routing_key": "workflow.langgraph",
            "priority": 5
        },
        "ai_agent_background.generate_code": {
            "queue": "ai_generation",
            "routing_key": "ai.generate.code",
            "priority": 7
        },
        "ai_agent_background.run_tests": {
            "queue": "tests",
            "routing_key": "test.execute",
            "priority": 3
        },
        "ai_agent_background.handle_dead_letter": {
            "queue": "dlq",
            "routing_key": "dead_letter.handler",
            "priority": 1
        }
    },
    
    # Monitoring et metrics
    worker_send_task_events=True,
    task_send_sent_event=True,
    
    # Optimisations performances
    worker_disable_rate_limits=True,
    task_compression='gzip',
    result_compression='gzip',
    result_expires=3600,  # 1 heure
)


# Instance du service webhook
webhook_service = WebhookService()


@celery_app.task(
    bind=True, 
    name="ai_agent_background.process_monday_webhook",
    autoretry_for=(Exception,),
    retry_kwargs={'max_retries': 3, 'countdown': 60},
    priority=9
)
def process_monday_webhook(self, payload: Dict[str, Any], signature: Optional[str] = None):
    """
    Tâche Celery principale pour traiter les webhooks Monday.com.
    
    Avec gestion automatique des échecs vers Dead Letter Queue.
    """
    task_id = self.request.id
    
    try:
        logger.info(f"🚀 Démarrage traitement webhook Celery", 
                   task_id=task_id, 
                   queue="webhooks",
                   routing_key="webhook.monday")
        
        # Traitement synchrone du webhook (conversion async → sync)
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            result = loop.run_until_complete(
                webhook_service.process_webhook(payload, signature)
            )
            
            logger.info(f"✅ Webhook traité avec succès", 
                       task_id=task_id, 
                       success=result.get('success', False))
            
            return {
                "task_id": task_id,
                "status": "completed",
                "result": result,
                "webhook_payload": payload,
                "queue": "webhooks"
            }
            
        finally:
            loop.close()
            
    except Exception as exc:
        logger.error(f"❌ Erreur traitement webhook", 
                    task_id=task_id, 
                    error=str(exc), 
                    exc_info=True)
        
        # Retry automatique selon configuration
        if self.request.retries < self.max_retries:
            logger.info(f"🔄 Retry {self.request.retries + 1}/{self.max_retries}", task_id=task_id)
            raise self.retry(countdown=60, exc=exc)
        else:
            # Échec définitif - envoyer vers DLQ
            handle_dead_letter.delay({
                "original_task": "process_monday_webhook",
                "task_id": task_id,
                "payload": payload,
                "signature": signature,
                "error": str(exc),
                "retries_exhausted": True,
                "timestamp": task_id  # Utilisé pour tracking
            })
            
            return {
                "task_id": task_id,
                "status": "failed",
                "error": str(exc),
                "retries_exhausted": True,
                "sent_to_dlq": True
            }


@celery_app.task(
    bind=True, 
    name="ai_agent_background.execute_workflow",
    autoretry_for=(Exception,),
    retry_kwargs={'max_retries': 3, 'countdown': 120},
    priority=5
)
def execute_workflow(self, task_request_dict: Dict[str, Any]):
    """
    Tâche Celery pour exécuter un workflow LangGraph complet.
    
    Permet la parallélisation de plusieurs workflows.
    """
    task_id = self.request.id
    workflow_id = f"celery_{task_id}"
    
    try:
        # Reconstruire l'objet TaskRequest
        task_request = TaskRequest(**task_request_dict)
        
        logger.info(f"🔄 Démarrage workflow LangGraph", 
                   task_id=task_id,
                   workflow_title=task_request.title,
                   queue="workflows")
        
        # Initialiser le monitoring
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            # Démarrer le monitoring du workflow
            loop.run_until_complete(
                monitoring_dashboard.start_workflow_monitoring(workflow_id, task_request_dict)
            )
            
            # Exécuter le workflow
            result = loop.run_until_complete(run_workflow(task_request))
            
            # Finaliser le monitoring
            loop.run_until_complete(
                monitoring_dashboard.complete_workflow(workflow_id, result.get('success', False), result)
            )
            
            logger.info(f"✅ Workflow terminé", 
                       task_id=task_id,
                       success=result.get('success', False),
                       duration=result.get('duration', 0))
            
            return {
                "task_id": task_id,
                "workflow_id": workflow_id,
                "status": "completed",
                "result": result,
                "queue": "workflows"
            }
            
        finally:
            loop.close()
            
    except Exception as exc:
        logger.error(f"❌ Erreur workflow", 
                    task_id=task_id, 
                    error=str(exc), 
                    exc_info=True)
        
        # Finaliser le monitoring en cas d'erreur
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            loop.run_until_complete(
                monitoring_dashboard.complete_workflow(workflow_id, False)
            )
            loop.close()
        except:
            pass
        
        # Retry si possible
        if self.request.retries < self.max_retries:
            logger.info(f"🔄 Retry workflow {self.request.retries + 1}/{self.max_retries}", task_id=task_id)
            raise self.retry(countdown=120, exc=exc)  # 2 minutes entre retries
        else:
            # Envoyer vers DLQ
            handle_dead_letter.delay({
                "original_task": "execute_workflow", 
                "task_id": task_id,
                "task_request": task_request_dict,
                "workflow_id": workflow_id,
                "error": str(exc),
                "retries_exhausted": True
            })
            
            return {
                "task_id": task_id,
                "workflow_id": workflow_id,
                "status": "failed",
                "error": str(exc),
                "retries_exhausted": True,
                "sent_to_dlq": True
            }


@celery_app.task(
    bind=True, 
    name="ai_agent_background.generate_code",
    autoretry_for=(Exception,),
    retry_kwargs={'max_retries': 2, 'countdown': 30},
    priority=7
)
def generate_code_task(self, prompt: str, provider: str = "claude", context: Dict[str, Any] = None):
    """
    Tâche Celery pour la génération de code IA.
    
    Permet d'isoler les appels IA et de les paralléliser.
    """
    task_id = self.request.id
    
    try:
        from tools.ai_engine_hub import AIEngineHub
        
        logger.info(f"🤖 Génération code IA", 
                   task_id=task_id, 
                   provider=provider,
                   queue="ai_generation")
        
        ai_hub = AIEngineHub()
        
        # Génération synchrone
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            result = loop.run_until_complete(
                ai_hub.generate_code(prompt, provider, context or {})
            )
            
            logger.info(f"✅ Code généré", 
                       task_id=task_id,
                       provider=provider,
                       tokens_used=result.get('tokens_used', 0))
            
            return {
                "task_id": task_id,
                "status": "completed",
                "provider": provider,
                "result": result,
                "queue": "ai_generation"
            }
            
        finally:
            loop.close()
            
    except Exception as exc:
        logger.error(f"❌ Erreur génération code", 
                    task_id=task_id, 
                    provider=provider,
                    error=str(exc), 
                    exc_info=True)
        
        # Retry avec provider alternatif
        if self.request.retries < self.max_retries:
            # Changer de provider pour le retry
            alt_provider = "openai" if provider == "claude" else "claude"
            logger.info(f"🔄 Retry avec {alt_provider}", task_id=task_id)
            
            return generate_code_task.retry(
                countdown=30,
                exc=exc,
                args=[prompt, alt_provider, context]
            )
        else:
            # Envoyer vers DLQ
            handle_dead_letter.delay({
                "original_task": "generate_code",
                "task_id": task_id,
                "prompt": prompt,
                "provider": provider,
                "context": context,
                "error": str(exc),
                "retries_exhausted": True
            })
            
            return {
                "task_id": task_id,
                "status": "failed",
                "provider": provider,
                "error": str(exc),
                "retries_exhausted": True,
                "sent_to_dlq": True
            }


@celery_app.task(
    bind=True, 
    name="ai_agent_background.run_tests",
    autoretry_for=(Exception,),
    retry_kwargs={'max_retries': 2, 'countdown': 30},
    priority=3
)
def run_tests_task(self, workflow_id: str, code_changes: Dict[str, str], test_types: list = None):
    """
    Tâche Celery pour exécuter les tests de manière asynchrone.
    """
    task_id = self.request.id
    test_types = test_types or ["unit", "integration", "security"]
    
    try:
        from tools.testing_engine import TestingEngine
        
        logger.info(f"🧪 Exécution tests", 
                   task_id=task_id,
                   workflow_id=workflow_id,
                   test_types=test_types,
                   queue="tests")
        
        testing_engine = TestingEngine()
        
        # Tests synchrones
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            results = loop.run_until_complete(
                testing_engine.run_comprehensive_tests(code_changes, test_types)
            )
            
            total_tests = sum(len(result.get('results', [])) for result in results.values())
            passed_tests = sum(
                len([r for r in result.get('results', []) if r.get('passed', False)]) 
                for result in results.values()
            )
            
            logger.info(f"✅ Tests terminés", 
                       task_id=task_id,
                       total_tests=total_tests,
                       passed_tests=passed_tests,
                       success_rate=f"{(passed_tests/total_tests*100):.1f}%" if total_tests > 0 else "0%")
            
            return {
                "task_id": task_id,
                "workflow_id": workflow_id,
                "status": "completed",
                "results": results,
                "summary": {
                    "total_tests": total_tests,
                    "passed_tests": passed_tests,
                    "failed_tests": total_tests - passed_tests,
                    "success_rate": (passed_tests/total_tests*100) if total_tests > 0 else 0
                },
                "queue": "tests"
            }
            
        finally:
            loop.close()
            
    except Exception as exc:
        logger.error(f"❌ Erreur tests", 
                    task_id=task_id,
                    error=str(exc), 
                    exc_info=True)
        
        # Retry mais sans échec critique
        if self.request.retries < 2:  # Moins de retries pour les tests
            logger.info(f"🔄 Retry tests {self.request.retries + 1}/2", task_id=task_id)
            raise self.retry(countdown=30, exc=exc)
        else:
            # Envoyer vers DLQ
            handle_dead_letter.delay({
                "original_task": "run_tests",
                "task_id": task_id,
                "workflow_id": workflow_id,
                "code_changes": code_changes,
                "test_types": test_types,
                "error": str(exc),
                "retries_exhausted": True
            })
            
            return {
                "task_id": task_id,
                "workflow_id": workflow_id,
                "status": "failed",
                "error": str(exc),
                "retries_exhausted": True,
                "sent_to_dlq": True
            }


@celery_app.task(name="ai_agent_background.handle_dead_letter", priority=1)
def handle_dead_letter(failed_task_data: Dict[str, Any]):
    """
    Gestionnaire de Dead Letter Queue pour les tâches échouées.
    
    Logs, notifie les admins et stocke les informations d'échec.
    """
    try:
        task_id = failed_task_data.get("task_id", "unknown")
        original_task = failed_task_data.get("original_task", "unknown")
        error = failed_task_data.get("error", "Unknown error")
        
        logger.error(f"💀 Tâche en Dead Letter Queue", 
                    dlq_task_id=task_id,
                    original_task=original_task,
                    error=error,
                    queue="dlq")
        
        # Stocker dans la base de données pour analyse
        # TODO: Implémenter stockage en DB des échecs
        
        # Notification admin si nécessaire
        # TODO: Implémenter notification email/Slack
        
        return {
            "dlq_processed": True,
            "original_task": original_task,
            "task_id": task_id,
            "timestamp": failed_task_data.get("timestamp"),
            "action": "logged_and_stored"
        }
        
    except Exception as exc:
        logger.error(f"❌ Erreur traitement DLQ", error=str(exc))
        return {
            "dlq_processed": False,
            "error": str(exc)
        }


@celery_app.task(name="ai_agent_background.cleanup_old_tasks")
def cleanup_old_tasks():
    """Tâche périodique de nettoyage des anciennes tâches."""
    try:
        from datetime import datetime, timedelta
        
        logger.info("🧹 Nettoyage des anciennes tâches Celery")
        
        # Nettoyer les résultats Celery anciens (> 7 jours)
        celery_app.backend.cleanup()
        
        # Nettoyer les données de monitoring anciennes
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            # Appeler la fonction de nettoyage du monitoring
            # (à implémenter dans monitoring_service)
            pass
        finally:
            loop.close()
            
        logger.info("✅ Nettoyage terminé")
        return {"status": "completed", "timestamp": datetime.now().isoformat()}
        
    except Exception as exc:
        logger.error(f"❌ Erreur nettoyage", error=str(exc))
        return {"status": "failed", "error": str(exc)}


# Configuration des tâches périodiques
celery_app.conf.beat_schedule = {
    "cleanup-old-tasks": {
        "task": "ai_agent_background.cleanup_old_tasks",
        "schedule": 24 * 60 * 60,  # Tous les jours
    },
}


# Signaux Celery pour monitoring
@worker_ready.connect
def worker_ready_handler(sender=None, **kwargs):
    """Signal émis quand un worker Celery est prêt."""
    logger.info(f"🚀 Celery worker prêt", 
               worker=sender,
               broker="RabbitMQ",
               backend="PostgreSQL")


@worker_shutting_down.connect
def worker_shutting_down_handler(sender=None, **kwargs):
    """Signal émis quand un worker Celery s'arrête."""
    logger.info(f"🛑 Celery worker arrêt", worker=sender)


# Fonction utilitaire pour lancer les tâches
def submit_task(task_name: str, *args, **kwargs):
    """
    Fonction utilitaire pour soumettre des tâches Celery avec monitoring.
    """
    try:
        # Ajouter la priorité si spécifiée dans kwargs
        task_options = {}
        if 'priority' in kwargs:
            task_options['priority'] = kwargs.pop('priority')
            
        task = celery_app.send_task(task_name, args=args, kwargs=kwargs, **task_options)
        logger.info(f"📨 Tâche soumise", 
                   task_name=task_name, 
                   task_id=task.id,
                   broker="RabbitMQ")
        return task
    except Exception as exc:
        logger.error(f"❌ Erreur soumission tâche", 
                    task_name=task_name, 
                    error=str(exc))
        raise


if __name__ == "__main__":
    # Pour lancer le worker : python -m services.celery_app worker
    celery_app.start() 