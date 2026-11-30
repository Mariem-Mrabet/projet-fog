"""Contrat d'interface entre les services (modèles Pydantic v2)."""
from typing import List, Optional

from pydantic import BaseModel, Field


class Passage(BaseModel):
    id: str = ""
    texte: str
    source: str = ""
    score: float = 0.0
    origine: str = "fog"  # "fog" (base locale de Fog 2) ou "cloud"


# ---- Fog 1
class AskIn(BaseModel):
    query: str = Field(..., min_length=1, max_length=20000)


class EmbedIn(BaseModel):
    texts: List[str]


# ---- Fog 2
class AnswerLocalIn(BaseModel):
    query: str
    embedding: List[float]
    force_cloud: bool = False  # posé par Fog 1 quand la requête dépasse MAX_MOTS


class SearchIn(BaseModel):
    embedding: List[float]
    k: int = 5


# ---- Fog 3
class GenerateIn(BaseModel):
    query: str
    passages: List[Passage] = Field(default_factory=list)
    verify: bool = False
    light: bool = False
    degraded: bool = False  # réponse de secours quand le Cloud ne répond pas


class ValidateIn(BaseModel):
    query: str
    passages: List[Passage] = Field(default_factory=list)
    answer: str
    light: bool = False


# ---- Cloud
class CloudAnswerIn(BaseModel):
    query: str
    embedding: List[float]
    local_passages: List[Passage] = Field(default_factory=list)


# ---- Fog 2 et Cloud : ingestion
class UpsertIn(BaseModel):
    ids: List[str]
    documents: List[str]
    embeddings: List[List[float]]
    metadatas: Optional[List[dict]] = None
