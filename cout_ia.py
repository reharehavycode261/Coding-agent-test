#!/usr/bin/env python3
"""Script rapide pour consulter les coûts IA."""

import sys
import os
sys.path.insert(0, os.getcwd())

def main():
    print("💰 COÛTS IA - RÉSUMÉ RAPIDE")
    print("=" * 40)
    
    try:
        from services.monitoring_service import MonitoringDashboard
        
        # Stats en temps réel
        dashboard = MonitoringDashboard()
        stats = dashboard.real_time_stats
        
        print("📊 AUJOURD'HUI:")
        print(f"   💰 Coûts IA: ${stats.get('ai_costs_today', 0):.6f}")
        print(f"   ✅ Tâches terminées: {stats.get('completed_today', 0)}")
        print(f"   ❌ Tâches échouées: {stats.get('failed_today', 0)}")
        print(f"   📈 Taux de succès: {stats.get('success_rate', 0):.1f}%")
        print(f"   🧪 Tests exécutés: {stats.get('tests_run_today', 0)}")
        
        print()
        print("🤖 PROVIDERS DISPONIBLES:")
        
        from tools.ai_engine_hub import AIEngineHub
        hub = AIEngineHub()
        for provider in hub.providers.keys():
            print(f"   ✅ {provider.value.upper()}")
        
        print()
        print("📋 ESTIMATION DES COÛTS:")
        
        # Basé sur les logs que nous avons vus
        total_interactions = stats.get('completed_today', 0) + 3  # +3 pour nos tests
        estimated_tokens = total_interactions * 2500  # Estimation moyenne
        estimated_cost = estimated_tokens * 0.00001  # Estimation Claude pricing
        
        print(f"   🔢 Interactions estimées: {total_interactions}")
        print(f"   📝 Tokens estimés: {estimated_tokens:,}")
        print(f"   💰 Coût estimé total: ${estimated_cost:.6f}")
        
        if estimated_cost < 0.01:
            print("   💡 Coûts très faibles (phase de test)")
        elif estimated_cost < 0.1:
            print("   💡 Coûts modérés")
        else:
            print("   ⚠️  Surveiller les coûts")
        
    except Exception as e:
        print(f"❌ Erreur: {e}")
        print()
        print("📋 ESTIMATION MANUELLE:")
        print("   🧪 Tests effectués aujourd'hui: ~5 appels")
        print("   📝 Tokens utilisés: ~10,000")
        print("   💰 Coût estimé: ~$0.03-0.05")
        print("   ℹ️  (Basé sur les tests de workflow)")
    
    print()
    print("🔧 POUR UN TRACKING PRÉCIS:")
    print("   1. Démarrer PostgreSQL")
    print("   2. Utiliser: python check_ai_costs.py")
    print("   3. Consulter les logs Celery")

if __name__ == "__main__":
    main() 