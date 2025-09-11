"""Modèles de données pour l'agent IA."""

from datetime import datetime
from typing import Dict, Any, Optional, List
from pydantic import BaseModel, Field
from enum import Enum


class TaskType(str, Enum):
    """Types de tâches supportées."""
    FEATURE = "feature"
    BUGFIX = "bugfix" 
    REFACTOR = "refactor"
    DOCUMENTATION = "documentation"
    TESTING = "testing"
    UI_CHANGE = "ui_change"
    PERFORMANCE = "performance"
    ANALYSIS = "analysis"  # Ajouté pour cohérence


class TaskPriority(str, Enum):
    """Niveaux de priorité des tâches."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class TaskRequest(BaseModel):
    """Requête de tâche pour l'agent IA."""
    task_id: str = Field(..., description="ID unique de la tâche")
    title: str = Field(..., description="Titre de la tâche")
    description: str = Field(..., description="Description détaillée")
    task_type: TaskType = Field(default=TaskType.FEATURE, description="Type de tâche")
    priority: TaskPriority = Field(default=TaskPriority.MEDIUM, description="Priorité")
    repository_url: Optional[str] = Field(None, description="URL du repository")
    branch_name: Optional[str] = Field(None, description="Nom de la branche")
    git_branch: Optional[str] = Field(None, description="Nom de la branche Git (alias)")
    base_branch: str = Field(default="main", description="Branche de base")
    acceptance_criteria: Optional[str] = Field(None, description="Critères d'acceptation")
    technical_context: Optional[str] = Field(None, description="Contexte technique")
    files_to_modify: Optional[List[str]] = Field(None, description="Fichiers à modifier")
    estimated_complexity: Optional[str] = Field(None, description="Complexité estimée")
    
    
class WorkflowStatus(str, Enum):
    """Statuts du workflow."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class WorkflowState(BaseModel):
    """État du workflow."""
    workflow_id: str = Field(..., description="ID du workflow")
    status: WorkflowStatus = Field(default=WorkflowStatus.PENDING)
    current_node: Optional[str] = Field(None, description="Nœud actuel")
    completed_nodes: List[str] = Field(default_factory=list)
    task: Optional[TaskRequest] = Field(None, description="Tâche en cours")
    results: Dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = Field(None, description="Erreur éventuelle")
    started_at: Optional[datetime] = Field(None)
    completed_at: Optional[datetime] = Field(None)

    
    class Config:
        use_enum_values = True


class MondayColumnValue(BaseModel):
    """Structure d'une valeur de colonne Monday.com."""
    text: Optional[str] = Field(None, description="Valeur textuelle")
    value: Optional[Any] = Field(None, description="Valeur structurée")
    changed_at: Optional[str] = Field(None, description="Timestamp du changement")


# class MondayEvent(BaseModel):
#     """Structure de l'événement Monday.com dans le webhook."""
#     pulseId: str = Field(..., description="ID de l'item Monday.com")  # Corrigé: str au lieu de int
#     boardId: str = Field(..., description="ID du board Monday.com")   # Corrigé: str au lieu de int
#     pulseName: str = Field(..., description="Nom/titre de l'item")
#     columnValues: Dict[str, MondayColumnValue] = Field(default_factory=dict, description="Valeurs des colonnes")
#     previousColumnValues: Optional[Dict[str, MondayColumnValue]] = Field(None, description="Anciennes valeurs")
#     newColumnValues: Optional[Dict[str, MondayColumnValue]] = Field(None, description="Nouvelles valeurs")
#     userId: Optional[int] = Field(None, description="ID de l'utilisateur qui a fait le changement")
#     triggeredAt: Optional[str] = Field(None, description="Timestamp du déclenchement")
class MondayEvent(BaseModel):
    """Structure de l'événement Monday.com dans le webhook."""
    pulseId: int = Field(..., description="ID de l'item Monday.com")  # ← Changé en int
    boardId: int = Field(..., description="ID du board Monday.com")   # ← Changé en int
    pulseName: str = Field(..., description="Nom/titre de l'item")
    columnValues: Dict[str, MondayColumnValue] = Field(default_factory=dict, description="Valeurs des colonnes")
    previousColumnValues: Optional[Dict[str, MondayColumnValue]] = Field(None, description="Anciennes valeurs")
    newColumnValues: Optional[Dict[str, MondayColumnValue]] = Field(None, description="Nouvelles valeurs")
    userId: Optional[int] = Field(None, description="ID de l'utilisateur qui a fait le changement")
    triggeredAt: Optional[str] = Field(None, description="Timestamp du déclenchement")

class WebhookPayload(BaseModel):
    """Payload complet reçu du webhook Monday.com avec exemples concrets."""
    
    # Challenge de validation Monday.com
    challenge: Optional[str] = Field(None, description="Challenge pour validation webhook")
    
    # Données de l'événement principal
    event: Optional[MondayEvent] = Field(None, description="Données de l'événement Monday.com")
    
    # Type d'événement
    type: Optional[str] = Field(None, description="Type d'événement (create_pulse, column_value_changed, etc.)")
    
    # Métadonnées du webhook
    triggerUuid: Optional[str] = Field(None, description="UUID unique du trigger")
    timestamp: Optional[str] = Field(None, description="Timestamp de l'événement")
    subscriptionId: Optional[str] = Field(None, description="ID de la subscription webhook")
    
    @classmethod
    def example_button_color_change(cls) -> "WebhookPayload":
        """Exemple : Changement de couleur de bouton."""
        return cls(
            event=MondayEvent(
                pulseId="1234567890",
                boardId="987654321",
                pulseName="Changer la couleur du bouton 'S'inscrire' en #4CAF50",
                columnValues={
                    "task_type": MondayColumnValue(text="Feature"),
                    "priority": MondayColumnValue(text="Medium"),
                    "repository_url": MondayColumnValue(text="https://github.com/user/frontend-app"),
                    "branch_name": MondayColumnValue(text="feature/green-signup-button"),
                    "description": MondayColumnValue(
                        text="Le designer demande de changer la couleur du bouton principal de #007bff (bleu) vers #4CAF50 (vert) pour améliorer la visibilité"
                    ),
                    "files_to_modify": MondayColumnValue(text="src/components/Button.css, src/components/SignupButton.tsx")
                },
                previousColumnValues={
                    "status": MondayColumnValue(text="Backlog")
                },
                newColumnValues={
                    "status": MondayColumnValue(text="À faire")
                }
            ),
            type="column_value_changed",
            triggerUuid="webhook-trigger-123",
            timestamp="2024-01-15T10:30:00Z"
        )
    
    @classmethod 
    def example_oauth_feature(cls) -> "WebhookPayload":
        """Exemple : Feature OAuth2 complexe."""
        return cls(
            event=MondayEvent(
                pulseId="2345678901",
                boardId="987654321",
                pulseName="Implémenter authentification OAuth2 avec Google",
                columnValues={
                    "task_type": MondayColumnValue(text="Feature"),
                    "priority": MondayColumnValue(text="High"),
                    "repository_url": MondayColumnValue(text="https://github.com/user/backend-api"),
                    "branch_name": MondayColumnValue(text="feature/oauth2-google"),
                    "description": MondayColumnValue(
                        text="Ajouter l'authentification OAuth2 avec Google dans l'API backend. "
                             "Inclure: 1) Endpoint /auth/google 2) Middleware de validation JWT "
                             "3) Tests d'intégration 4) Documentation API"
                    ),
                    "acceptance_criteria": MondayColumnValue(
                        text="- L'utilisateur peut se connecter avec Google\n"
                             "- JWT valide généré\n" 
                             "- Tests coverage > 90%\n"
                             "- Documentation Swagger mise à jour"
                    ),
                    "estimated_complexity": MondayColumnValue(text="High"),
                    "files_to_modify": MondayColumnValue(
                        text="src/auth/oauth.py, src/middleware/jwt.py, tests/test_oauth.py, docs/api.md"
                    )
                }
            ),
            type="create_pulse",
            triggerUuid="webhook-trigger-456",
            timestamp="2024-01-15T14:45:00Z"
        )
    
    @classmethod
    def example_bug_fix(cls) -> "WebhookPayload":
        """Exemple : Correction de bug."""
        return cls(
            event=MondayEvent(
                pulseId="3456789012", 
                boardId="987654321",
                pulseName="Corriger le bug de validation email",
                columnValues={
                    "task_type": MondayColumnValue(text="Bug"),
                    "priority": MondayColumnValue(text="Urgent"),
                    "repository_url": MondayColumnValue(text="https://github.com/user/frontend-app"),
                    "branch_name": MondayColumnValue(text="bugfix/email-validation"),
                    "description": MondayColumnValue(
                        text="La validation d'email échoue pour les domaines avec des tirets. "
                             "Erreur: 'Invalid email format' pour test-user@sub-domain.com"
                    ),
                    "technical_context": MondayColumnValue(
                        text="Le regex actuel ne prend pas en compte les tirets dans les domaines. "
                             "Localisation: src/utils/validation.js ligne 45"
                    ),
                    "acceptance_criteria": MondayColumnValue(
                        text="- Emails avec tirets dans le domaine acceptés\n"
                             "- Tests unitaires mis à jour\n"
                             "- Pas de régression sur validation existante"
                    )
                }
            ),
            type="create_pulse",
            triggerUuid="webhook-trigger-789",
            timestamp="2024-01-15T16:20:00Z"
        )
    
    # def extract_task_info(self) -> Optional[Dict[str, Any]]:
    #     """Extrait les informations de tâche du payload webhook."""
    #     if not self.event:
    #         return None
            
    #     # Extraction des valeurs de colonnes
    #     columns = self.event.columnValues
        
    #     # Mapping des colonnes vers les champs TaskRequest
    #     task_info = {
    #         "task_id": str(self.event.pulseId),  # Corrigé: assurer la conversion en str
    #         "title": self.event.pulseName,
    #         "description": columns.get("description", MondayColumnValue()).text or "",
    #         "task_type": columns.get("task_type", MondayColumnValue()).text or "feature",
    #         "priority": columns.get("priority", MondayColumnValue()).text or "medium", 
    #         "repository_url": columns.get("repository_url", MondayColumnValue()).text or "",
    #         "branch_name": columns.get("branch_name", MondayColumnValue()).text,
    #         "acceptance_criteria": columns.get("acceptance_criteria", MondayColumnValue()).text,
    #         "technical_context": columns.get("technical_context", MondayColumnValue()).text,
    #         "estimated_complexity": columns.get("estimated_complexity", MondayColumnValue()).text,
    #     }
        
    #     # Parsing des fichiers à modifier si spécifiés
    #     files_text = columns.get("files_to_modify", MondayColumnValue()).text
    #     if files_text:
    #         task_info["files_to_modify"] = [f.strip() for f in files_text.split(",")]
        
    #     return task_info

    def extract_task_info(self) -> Optional[Dict[str, Any]]:
        """Extrait les informations de tâche du payload webhook."""
        if not self.event:
            return None
            
        # Extraction des valeurs de colonnes
        columns = self.event.columnValues
        
        # Mapping des colonnes vers les champs TaskRequest
        task_info = {
            "task_id": str(self.event.pulseId),  # ← Conversion en string ici
            "title": self.event.pulseName,
            "description": columns.get("description", MondayColumnValue()).text or "",
            "task_type": columns.get("task_type", MondayColumnValue()).text or "feature",
            "priority": columns.get("priority", MondayColumnValue()).text or "medium", 
            "repository_url": columns.get("repository_url", MondayColumnValue()).text or "",
            "branch_name": columns.get("branch_name", MondayColumnValue()).text,
            "acceptance_criteria": columns.get("acceptance_criteria", MondayColumnValue()).text,
            "technical_context": columns.get("technical_context", MondayColumnValue()).text,
            "estimated_complexity": columns.get("estimated_complexity", MondayColumnValue()).text,
        }
        
        # Parsing des fichiers à modifier si spécifiés
        files_text = columns.get("files_to_modify", MondayColumnValue()).text
        if files_text:
            task_info["files_to_modify"] = [f.strip() for f in files_text.split(",")]
        
        return task_info

class ErrorResponse(BaseModel):
    """Réponse d'erreur standardisée."""
    error: str = Field(..., description="Message d'erreur")
    details: Optional[str] = Field(None, description="Détails supplémentaires")
    timestamp: datetime = Field(default_factory=datetime.now)


class TaskStatusResponse(BaseModel):
    """Réponse de statut de tâche."""
    task_id: str = Field(..., description="ID de la tâche")
    status: WorkflowStatus = Field(..., description="Statut actuel")
    progress: int = Field(default=0, description="Progression en %")
    current_step: Optional[str] = Field(None, description="Étape actuelle")
    estimated_completion: Optional[datetime] = Field(None, description="Completion estimée")
    result_url: Optional[str] = Field(None, description="URL du résultat")


class GitOperationResult(BaseModel):
    """Résultat d'une opération Git."""
    success: bool = Field(..., description="Succès de l'opération")
    message: str = Field(..., description="Message de résultat")
    branch: Optional[str] = Field(None, description="Branche concernée")
    commit_hash: Optional[str] = Field(None, description="Hash du commit")
    error: Optional[str] = Field(None, description="Message d'erreur si échec")


class PullRequestInfo(BaseModel):
    """Informations d'une Pull Request."""
    number: int = Field(..., description="Numéro de la PR")
    title: str = Field(..., description="Titre de la PR")
    url: str = Field(..., description="URL de la PR")
    branch: str = Field(..., description="Branche source")
    base_branch: str = Field(..., description="Branche de destination")
    status: str = Field(..., description="Statut de la PR")
    created_at: datetime = Field(..., description="Date de création")


class TestResult(BaseModel):
    """Résultat de tests."""
    success: bool = Field(..., description="Tests réussis")
    test_type: str = Field(..., description="Type de test")
    total_tests: int = Field(default=0, description="Nombre total de tests")
    passed_tests: int = Field(default=0, description="Tests réussis")
    failed_tests: int = Field(default=0, description="Tests échoués")
    coverage_percentage: Optional[float] = Field(None, description="Pourcentage de couverture")
    output: str = Field(default="", description="Sortie des tests")
    error: Optional[str] = Field(None, description="Message d'erreur")