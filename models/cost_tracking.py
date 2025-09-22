from sqlalchemy import Column, Integer, String, Float, DateTime
from sqlalchemy.ext.declarative import declarative_base

Base = declarative_base()

class AICost(Base):
    """Modèle pour stocker les coûts d'utilisation des providers IA"""
    __tablename__ = "ai_costs"
    
    id = Column(Integer, primary_key=True)
    provider = Column(String, nullable=False)
    tokens_used = Column(Integer)
    cost = Column(Float)
    timestamp = Column(DateTime)

    def __repr__(self):
        return f"<AICost(provider='{self.provider}', tokens={self.tokens_used}, cost={self.cost})>"