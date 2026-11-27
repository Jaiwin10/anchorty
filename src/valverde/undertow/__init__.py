"""UNDERTOW - VALVERDE's predictive failure-intelligence lab.

Finds the hidden currents in a knowledge base that pull agents under (contradictions, look-alike passages,
gaps), predicts which tests will fail before they run, attacks the agent where the graph says it is weak,
and scores its own predictions against reality.
"""

from valverde.undertow.graph import KnowledgeGraph, build_graph
from valverde.undertow.hardening import apply_preflight
from valverde.undertow.predictor import Prediction, Predictor, evaluate_predictions
from valverde.undertow.redteam import RedTeamReport, run_redteam

__all__ = [
    "KnowledgeGraph",
    "Prediction",
    "Predictor",
    "RedTeamReport",
    "apply_preflight",
    "build_graph",
    "evaluate_predictions",
    "run_redteam",
]
