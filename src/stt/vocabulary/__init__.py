"""Offline post-recognition matching. No GUI, recorder or provider dependencies."""

from .matching import Engine, Hit, Outcome
from .models import PERSONAL, Book, Term
from .repository import Repository

__all__ = ["PERSONAL", "Book", "Engine", "Hit", "Outcome", "Repository", "Term"]
