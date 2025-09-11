"""Fonctions utilitaires diverses."""

import hashlib
import hmac
import re
from typing import Any, Dict, Optional
from datetime import datetime
import os


def validate_webhook_signature(payload: Dict[str, Any], signature: str, secret: str) -> bool:
    """
    Valide la signature HMAC d'un webhook.
    
    Args:
        payload: Données du webhook
        signature: Signature reçue
        secret: Clé secrète
        
    Returns:
        True si la signature est valide
    """
    try:
        import json
        payload_bytes = json.dumps(payload, sort_keys=True).encode('utf-8')
        
        expected_signature = hmac.new(
            secret.encode('utf-8'),
            payload_bytes,
            hashlib.sha256
        ).hexdigest()
        
        return hmac.compare_digest(signature, expected_signature)
        
    except Exception:
        return False


def sanitize_branch_name(name: str) -> str:
    """
    Nettoie un nom pour créer une branche Git valide.
    
    Args:
        name: Nom à nettoyer
        
    Returns:
        Nom de branche valide
    """
    # Convertir en minuscules
    clean_name = name.lower()
    
    # Remplacer les espaces et caractères spéciaux par des tirets
    clean_name = re.sub(r'[^\w\s-]', '', clean_name)
    clean_name = re.sub(r'\s+', '-', clean_name)
    
    # Supprimer les tirets multiples
    clean_name = re.sub(r'-+', '-', clean_name)
    
    # Supprimer les tirets en début/fin
    clean_name = clean_name.strip('-')
    
    # Limiter la longueur
    if len(clean_name) > 50:
        clean_name = clean_name[:50].rstrip('-')
    
    # S'assurer qu'il reste quelque chose
    if not clean_name:
        clean_name = "unnamed-branch"
    
    return clean_name


def generate_unique_branch_name(base_name: str, prefix: str = "feature") -> str:
    """
    Génère un nom de branche unique avec timestamp.
    
    Args:
        base_name: Nom de base
        prefix: Préfixe (feature, bugfix, etc.)
        
    Returns:
        Nom de branche unique
    """
    clean_base = sanitize_branch_name(base_name)
    timestamp = datetime.now().strftime("%m%d-%H%M")
    
    return f"{prefix}/{clean_base}-{timestamp}"


def extract_error_details(error: Exception) -> Dict[str, Any]:
    """
    Extrait les détails d'une exception pour le logging.
    
    Args:
        error: Exception à analyser
        
    Returns:
        Dictionnaire avec les détails de l'erreur
    """
    import traceback
    
    return {
        "type": type(error).__name__,
        "message": str(error),
        "traceback": traceback.format_exc() if hasattr(error, '__traceback__') else None
    }


def format_duration(seconds: float) -> str:
    """
    Formate une durée en secondes en format lisible.
    
    Args:
        seconds: Durée en secondes
        
    Returns:
        Chaîne formatée (ex: "2m 30s")
    """
    if seconds < 1:
        return f"{seconds:.2f}s"
    elif seconds < 60:
        return f"{int(seconds)}s"
    elif seconds < 3600:
        minutes = int(seconds // 60)
        remaining_seconds = int(seconds % 60)
        return f"{minutes}m {remaining_seconds}s"
    else:
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        return f"{hours}h {minutes}m"


def truncate_text(text: str, max_length: int = 100, suffix: str = "...") -> str:
    """
    Tronque un texte s'il dépasse la longueur maximale.
    
    Args:
        text: Texte à tronquer
        max_length: Longueur maximale
        suffix: Suffixe à ajouter si tronqué
        
    Returns:
        Texte éventuellement tronqué
    """
    if len(text) <= max_length:
        return text
    
    return text[:max_length - len(suffix)] + suffix


def safe_get_nested(data: Dict[str, Any], keys: str, default: Any = None) -> Any:
    """
    Récupère une valeur dans un dictionnaire imbriqué de manière sécurisée.
    
    Args:
        data: Dictionnaire source
        keys: Clés séparées par des points (ex: "user.profile.name")
        default: Valeur par défaut
        
    Returns:
        Valeur trouvée ou valeur par défaut
    """
    try:
        current = data
        for key in keys.split('.'):
            current = current[key]
        return current
    except (KeyError, TypeError, AttributeError):
        return default


def merge_dicts(*dicts: Dict[str, Any]) -> Dict[str, Any]:
    """
    Fusionne plusieurs dictionnaires.
    
    Args:
        *dicts: Dictionnaires à fusionner
        
    Returns:
        Dictionnaire fusionné
    """
    result = {}
    for d in dicts:
        if d:
            result.update(d)
    return result


def is_valid_git_branch_name(name: str) -> bool:
    """
    Vérifie si un nom est valide pour une branche Git.
    
    Args:
        name: Nom à vérifier
        
    Returns:
        True si le nom est valide
    """
    if not name:
        return False
    
    # Règles Git pour les noms de branches
    # - Pas de caractères spéciaux problématiques
    # - Pas de doubles slashes
    # - Pas de points en fin
    # - etc.
    
    invalid_patterns = [
        r'\.\.', r'\s', r'~', r'\^', r':', r'\?', r'\*', r'\[',
        r'\\', r'//', r'@\{', r'^\.', r'\.$', r'\.lock$'
    ]
    
    for pattern in invalid_patterns:
        if re.search(pattern, name):
            return False
    
    return True


def extract_repo_info_from_url(url: str) -> Optional[Dict[str, str]]:
    """
    Extrait les informations d'un repository depuis une URL Git.
    
    Args:
        url: URL du repository
        
    Returns:
        Dictionnaire avec owner, repo, etc. ou None
    """
    try:
        # Nettoyer l'URL
        clean_url = url.strip()
        if clean_url.endswith('.git'):
            clean_url = clean_url[:-4]
        
        # Patterns pour différents formats d'URL
        patterns = [
            r'github\.com[:/]([^/]+)/([^/]+)',
            r'gitlab\.com[:/]([^/]+)/([^/]+)',
            r'bitbucket\.org[:/]([^/]+)/([^/]+)'
        ]
        
        for pattern in patterns:
            match = re.search(pattern, clean_url)
            if match:
                return {
                    "owner": match.group(1),
                    "repo": match.group(2),
                    "full_name": f"{match.group(1)}/{match.group(2)}"
                }
        
        return None
        
    except Exception:
        return None

# Etapes de l'optimisation
def sanitize_filename(filename: str) -> str:
    """
    Nettoie un nom de fichier pour qu'il soit valide sur tous les OS.
    
    Args:
        filename: Nom de fichier à nettoyer
        
    Returns:
        Nom de fichier nettoyé
    """
    # Caractères interdits sur Windows/Linux/Mac
    invalid_chars = r'[<>:"/\\|?*\x00-\x1f]'
    
    clean_name = re.sub(invalid_chars, '_', filename)
    
    # Supprimer les points en début/fin
    clean_name = clean_name.strip('. ')
    
    # Limiter la longueur (255 caractères max sur la plupart des FS)
    if len(clean_name) > 200:
        name, ext = os.path.splitext(clean_name)
        clean_name = name[:200-len(ext)] + ext
    
    return clean_name or "unnamed_file"


def create_status_emoji(success: bool, partial: Optional[bool] = None) -> str:
    """
    Retourne un emoji basé sur le statut.
    
    Args:
        success: Succès complet
        partial: Succès partiel (optionnel)
        
    Returns:
        Emoji approprié
    """
    if success:
        return "✅"
    elif partial:
        return "⚠️"
    else:
        return "❌"


def parse_test_output(output: str) -> Dict[str, Any]:
    """
    Parse la sortie de tests pour extraire des informations utiles.
    
    Args:
        output: Sortie des tests
        
    Returns:
        Informations extraites
    """
    result = {
        "total_tests": 0,
        "passed": 0,
        "failed": 0,
        "errors": [],
        "framework": "unknown"
    }
    
    # Patterns pour différents frameworks de test
    patterns = {
        "pytest": {
            "total": r'(\d+) passed',
            "failed": r'(\d+) failed',
            "framework": "pytest"
        },
        "jest": {
            "total": r'Tests:\s+(\d+) passed',
            "failed": r'(\d+) failed',
            "framework": "jest"
        },
        "unittest": {
            "total": r'Ran (\d+) tests',
            "failed": r'FAILED \(.*failures=(\d+)',
            "framework": "unittest"
        }
    }
    
    for framework, pattern_dict in patterns.items():
        if framework.lower() in output.lower():
            result["framework"] = framework
            
            # Extraire les nombres
            for key, pattern in pattern_dict.items():
                if key in ["total", "failed"]:
                    match = re.search(pattern, output)
                    if match:
                        result[key if key != "total" else "total_tests"] = int(match.group(1))
            
            break
    
    # Calculer les tests réussis
    result["passed"] = max(0, result["total_tests"] - result["failed"])
    
    # Extraire les erreurs (lignes contenant "FAIL", "ERROR", etc.)
    error_patterns = [r'FAIL.*', r'ERROR.*', r'AssertionError.*', r'TypeError.*']
    
    for pattern in error_patterns:
        matches = re.findall(pattern, output, re.MULTILINE)
        result["errors"].extend(matches[:5])  # Limiter à 5 erreurs
    
    return result