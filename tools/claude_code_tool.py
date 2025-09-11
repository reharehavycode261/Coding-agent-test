"""Outil Claude Code SDK pour l'écriture et la modification de code."""

import os
import tempfile
import subprocess
import time
from typing import Any, Dict, List, Optional
from pydantic import Field
from anthropic import Client

from .base_tool import BaseTool
from models.schemas import TaskRequest, WorkflowState, TestResult


class ClaudeCodeTool(BaseTool):
    """Outil pour l'écriture et la modification de code avec Claude."""
    
    name: str = "claude_code_tool"
    description: str = """
    Outil pour écrire, modifier et tester du code.
    Utilise Claude pour générer du code de qualité.
    
    Fonctionnalités:
    - Lire des fichiers de code
    - Écrire/modifier des fichiers
    - Exécuter des commandes système
    - Lancer des tests
    - Analyser des erreurs
    """
    
    anthropic_client: Optional[Client] = Field(default=None)
    working_directory: Optional[str] = Field(default=None)
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.anthropic_client = Client(api_key=self.settings.anthropic_api_key)
    
    async def _arun(self, action: str, **kwargs) -> Dict[str, Any]:
        """Exécute une action avec Claude Code."""
        try:
            if action == "read_file":
                return await self._read_file(kwargs.get("file_path"))
            elif action == "write_file":
                return await self._write_file(
                    kwargs.get("file_path"), 
                    kwargs.get("content")
                )
            elif action == "modify_file":
                return await self._modify_file(
                    kwargs.get("file_path"),
                    kwargs.get("description"),
                    kwargs.get("context", {})
                )
            elif action == "execute_command":
                return await self._execute_command(kwargs.get("command"))
            elif action == "run_tests":
                return await self._run_tests(kwargs.get("test_command", "npm test"))
            elif action == "setup_environment":
                return await self._setup_environment(kwargs.get("repo_url"), kwargs.get("branch"))
            else:
                raise ValueError(f"Action non supportée: {action}")
                
        except Exception as e:
            return self.handle_error(e, f"claude_code_tool.{action}")
    
    async def _read_file(self, file_path: str) -> Dict[str, Any]:
        """Lit le contenu d'un fichier."""
        try:
            full_path = self._get_full_path(file_path)
            with open(full_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            self.log_operation(f"Lecture fichier {file_path}", True)
            return {
                "success": True,
                "content": content,
                "file_path": file_path
            }
        except Exception as e:
            return self.handle_error(e, f"lecture du fichier {file_path}")
    
    async def _write_file(self, file_path: str, content: str) -> Dict[str, Any]:
        """Écrit du contenu dans un fichier."""
        try:
            full_path = self._get_full_path(file_path)
            os.makedirs(os.path.dirname(full_path), exist_ok=True)
            
            with open(full_path, 'w', encoding='utf-8') as f:
                f.write(content)
            
            self.log_operation(f"Écriture fichier {file_path}", True)
            return {
                "success": True,
                "file_path": file_path,
                "bytes_written": len(content.encode('utf-8'))
            }
        except Exception as e:
            return self.handle_error(e, f"écriture du fichier {file_path}")
    
    async def _modify_file(self, file_path: str, description: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """Modifie un fichier existant avec l'aide de Claude."""
        try:
            # Lire le fichier actuel
            current_content_result = await self._read_file(file_path)
            if not current_content_result["success"]:
                return current_content_result
            
            current_content = current_content_result["content"]
            
            # Construire le prompt pour Claude
            prompt = f"""
Tu es un développeur expert. Tu dois modifier le fichier suivant selon la description fournie.

Fichier: {file_path}
Contenu actuel:
```
{current_content}
```

Description de la modification à effectuer:
{description}

Contexte supplémentaire:
{context}

Réponds UNIQUEMENT avec le nouveau contenu complet du fichier, sans explication.
"""
            
            # Appeler Claude avec tracking du temps
            start_time = time.time()
            response = self.anthropic_client.messages.create(
                model="claude-3-5-sonnet-20241022",
                max_tokens=4000,
                messages=[{"role": "user", "content": prompt}]
            )
            latency_ms = int((time.time() - start_time) * 1000)
            
            new_content = response.content[0].text.strip()
            
            # Calculer les tokens et coût
            token_usage = {}
            total_tokens = 0
            estimated_cost = 0.0
            
            if hasattr(response, 'usage') and response.usage:
                input_tokens = response.usage.input_tokens or 0
                output_tokens = response.usage.output_tokens or 0
                total_tokens = input_tokens + output_tokens
                
                # Tarification Claude 3.5 Sonnet
                estimated_cost = (input_tokens * 0.000003) + (output_tokens * 0.000015)
                
                token_usage = {
                    "prompt_tokens": input_tokens,
                    "completion_tokens": output_tokens,
                    "total_tokens": total_tokens
                }
                
                # Log au monitoring pour agrégation
                workflow_id = context.get("workflow_id", "unknown")
                
                # Import local pour éviter les imports circulaires
                from services.monitoring_service import monitoring_dashboard
                await monitoring_dashboard.log_ai_usage(
                    workflow_id, "claude", total_tokens, estimated_cost
                )
                
                # Sauvegarder l'interaction en base (si run_step_id disponible)
                run_step_id = context.get("run_step_id")
                if run_step_id:
                    await monitoring_dashboard.save_ai_interaction(
                        run_step_id=run_step_id,
                        provider="claude",
                        model_name="claude-3-5-sonnet-20241022", 
                        prompt=prompt,
                        response=new_content,
                        token_usage=token_usage,
                        latency_ms=latency_ms
                    )
            
            # Écrire le nouveau contenu
            write_result = await self._write_file(file_path, new_content)
            if write_result["success"]:
                self.log_operation(f"Modification fichier {file_path}", True, 
                                 metadata={"tokens": total_tokens, "cost": estimated_cost})
                write_result["modification_description"] = description
                write_result["tokens_used"] = total_tokens
                write_result["estimated_cost"] = estimated_cost
            
            return write_result
            
        except Exception as e:
            return self.handle_error(e, f"modification du fichier {file_path}")
    
    async def _execute_command(self, command: str) -> Dict[str, Any]:
        """Exécute une commande système."""
        try:
            cwd = self.working_directory or os.getcwd()
            
            result = subprocess.run(
                command,
                shell=True,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=300  # 5 minutes timeout
            )
            
            success = result.returncode == 0
            self.log_operation(f"Commande: {command}", success, 
                             f"Code: {result.returncode}")
            
            return {
                "success": success,
                "command": command,
                "exit_code": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr
            }
            
        except subprocess.TimeoutExpired:
            return self.handle_error(
                TimeoutError("Commande expirée"), 
                f"exécution de la commande: {command}"
            )
        except Exception as e:
            return self.handle_error(e, f"exécution de la commande: {command}")
    
    async def _run_tests(self, test_command: str) -> TestResult:
        """Lance les tests et retourne le résultat structuré."""
        start_time = time.time()
        
        try:
            result = await self._execute_command(test_command)
            duration = time.time() - start_time
            
            test_result = TestResult(
                success=result["success"],
                test_type="automated",
                exit_code=result["exit_code"],
                stdout=result["stdout"],
                stderr=result["stderr"],
                duration=duration,
                test_command=test_command
            )
            
            self.log_operation("Tests", test_result.success, 
                             metadata={"duration": duration, "test_command": test_command})
            return test_result
            
        except Exception as e:
            duration = time.time() - start_time
            self.logger.error(f"Erreur lors des tests: {e}")
            return TestResult(
                success=False,
                test_type="error",
                exit_code=-1,
                stdout="",
                stderr=str(e),
                duration=duration,
                test_command=test_command
            )
    
    async def _setup_environment(self, repo_url: str, branch: str) -> Dict[str, Any]:
        """Configure l'environnement de travail."""
        try:
            # Créer un répertoire temporaire de travail
            self.working_directory = tempfile.mkdtemp(prefix="ai_agent_")
            
            # Cloner le repository
            clone_result = await self._execute_command(f"git clone {repo_url} .")
            if not clone_result["success"]:
                return clone_result
            
            # Créer et checkout la nouvelle branche
            checkout_result = await self._execute_command(f"git checkout -b {branch}")
            if not checkout_result["success"]:
                return checkout_result
            
            # Installer les dépendances (tenter plusieurs gestionnaires)
            install_commands = [
                "npm install",
                "pip install -r requirements.txt",
                "yarn install"
            ]
            
            for cmd in install_commands:
                if os.path.exists(os.path.join(self.working_directory, 
                                             "package.json" if "npm" in cmd else "requirements.txt")):
                    install_result = await self._execute_command(cmd)
                    if install_result["success"]:
                        break
            
            self.log_operation("Configuration environnement", True, 
                             f"Branche: {branch}, Répertoire: {self.working_directory}")
            
            return {
                "success": True,
                "working_directory": self.working_directory,
                "branch": branch,
                "repo_url": repo_url
            }
            
        except Exception as e:
            return self.handle_error(e, "configuration de l'environnement")
    
    def _get_full_path(self, file_path: str) -> str:
        """Retourne le chemin complet d'un fichier."""
        if os.path.isabs(file_path):
            return file_path
        
        base_dir = self.working_directory or os.getcwd()
        return os.path.join(base_dir, file_path) 