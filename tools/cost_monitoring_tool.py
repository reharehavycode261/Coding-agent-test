from datetime import datetime
from typing import Dict, List, Optional
import json

class CostMonitoringTool:
    def __init__(self):
        self.cost_history: List[Dict] = []
        self.pricing = {
            'gpt-4': 0.03,  # $0.03 per 1K tokens
            'gpt-3.5-turbo': 0.002,  # $0.002 per 1K tokens
            'default': 0.01  # Default cost per 1K tokens
        }

    def calculate_cost(self, model: str, tokens: int) -> float:
        """Calculate the cost for a specific AI model usage"""
        cost_per_1k = self.pricing.get(model, self.pricing['default'])
        return (tokens / 1000) * cost_per_1k

    def record_usage(self, model: str, tokens: int, timestamp: Optional[datetime] = None) -> Dict:
        """Record a new usage entry and return the cost details"""
        if timestamp is None:
            timestamp = datetime.now()

        cost = self.calculate_cost(model, tokens)
        usage_entry = {
            'timestamp': timestamp.isoformat(),
            'model': model,
            'tokens': tokens,
            'cost': cost
        }
        self.cost_history.append(usage_entry)
        return usage_entry

    def get_total_cost(self, start_time: Optional[datetime] = None, end_time: Optional[datetime] = None) -> float:
        """Get total cost within a time range"""
        total = 0.0
        for entry in self.cost_history:
            entry_time = datetime.fromisoformat(entry['timestamp'])
            if start_time and entry_time < start_time:
                continue
            if end_time and entry_time > end_time:
                continue
            total += entry['cost']
        return total

    def get_cost_breakdown(self) -> Dict[str, float]:
        """Get cost breakdown by model"""
        breakdown = {}
        for entry in self.cost_history:
            model = entry['model']
            cost = entry['cost']
            breakdown[model] = breakdown.get(model, 0.0) + cost
        return breakdown

    def export_cost_history(self, file_path: str) -> None:
        """Export cost history to a JSON file"""
        with open(file_path, 'w') as f:
            json.dump(self.cost_history, f, indent=2)

    def import_cost_history(self, file_path: str) -> None:
        """Import cost history from a JSON file"""
        with open(file_path, 'r') as f:
            self.cost_history = json.load(f)