import pytest
from unittest.mock import MagicMock, patch
from pathlib import Path
import sys

# Add apps/backend to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent / "apps" / "backend"))

from prediction.predictor import BugPredictor
from prediction import generate_subtask_checklist
from prediction.models import PreImplementationChecklist, PredictedIssue

@pytest.fixture
def spec_dir(tmp_path):
    """Fixture for temporary spec directory."""
    d = tmp_path / "spec-001"
    d.mkdir()
    (d / "memory").mkdir()
    return d

@pytest.fixture
def subtask():
    """Fixture for a sample subtask."""
    return {
        "id": "test-task",
        "description": "Test subtask description",
        "files_to_modify": ["file1.py"],
        "patterns_from": ["ref1.py"]
    }

class TestBugPredictor:
    def test_init(self, spec_dir):
        """Test initialization of BugPredictor."""
        predictor = BugPredictor(spec_dir)
        assert predictor.spec_dir == spec_dir
        assert predictor.memory_dir == spec_dir / "memory"
        assert predictor.memory_loader is not None
        assert predictor.risk_analyzer is not None
        assert predictor.checklist_generator is not None
        assert predictor.formatter is not None

    @patch("prediction.predictor.MemoryLoader")
    @patch("prediction.predictor.RiskAnalyzer")
    @patch("prediction.predictor.ChecklistGenerator")
    def test_generate_checklist(self, MockGenerator, MockAnalyzer, MockLoader, spec_dir, subtask):
        """Test generate_checklist orchestration."""
        # Setup mocks
        mock_loader = MockLoader.return_value
        mock_loader.load_attempt_history.return_value = [{"id": "h1"}]
        mock_loader.load_patterns.return_value = ["p1"]
        mock_loader.load_gotchas.return_value = ["g1"]

        mock_analyzer = MockAnalyzer.return_value
        mock_analyzer.analyze_subtask_risks.return_value = [PredictedIssue("cat", "desc", "high", "prev")]

        mock_generator = MockGenerator.return_value
        expected_checklist = PreImplementationChecklist("test-task", "Test subtask description")
        mock_generator.generate_checklist.return_value = expected_checklist

        # Execute
        predictor = BugPredictor(spec_dir)
        checklist = predictor.generate_checklist(subtask)

        # Verify
        assert checklist == expected_checklist
        mock_loader.load_attempt_history.assert_called_once()
        mock_loader.load_patterns.assert_called_once()
        mock_loader.load_gotchas.assert_called_once()
        mock_analyzer.analyze_subtask_risks.assert_called_once_with(subtask, [{"id": "h1"}])
        mock_generator.generate_checklist.assert_called_once_with(
            subtask=subtask,
            predicted_issues=mock_analyzer.analyze_subtask_risks.return_value,
            known_patterns=["p1"],
            known_gotchas=["g1"]
        )

    def test_format_checklist_markdown(self, spec_dir):
        """Test format_checklist_markdown delegation."""
        predictor = BugPredictor(spec_dir)
        predictor.formatter = MagicMock()
        checklist = PreImplementationChecklist("test-task", "desc")

        predictor.format_checklist_markdown(checklist)

        predictor.formatter.format_markdown.assert_called_once_with(checklist)

    @patch("prediction.predictor.MemoryLoader")
    def test_backward_compatibility_loaders(self, MockLoader, spec_dir):
        """Test backward compatibility loader methods."""
        predictor = BugPredictor(spec_dir)
        mock_loader = predictor.memory_loader

        predictor.load_known_gotchas()
        mock_loader.load_gotchas.assert_called_once()

        predictor.load_known_patterns()
        mock_loader.load_patterns.assert_called_once()

        predictor.load_attempt_history()
        mock_loader.load_attempt_history.assert_called_once()

    @patch("prediction.predictor.RiskAnalyzer")
    @patch("prediction.predictor.MemoryLoader")
    def test_backward_compatibility_analyzer(self, MockLoader, MockAnalyzer, spec_dir, subtask):
        """Test backward compatibility analyzer methods."""
        predictor = BugPredictor(spec_dir)
        mock_loader = predictor.memory_loader
        mock_analyzer = predictor.risk_analyzer

        history = [{"id": "h1"}]
        mock_loader.load_attempt_history.return_value = history

        # analyze_subtask_risks
        predictor.analyze_subtask_risks(subtask)
        mock_loader.load_attempt_history.assert_called_once()
        mock_analyzer.analyze_subtask_risks.assert_called_once_with(subtask, history)

        # get_similar_past_failures
        mock_loader.load_attempt_history.reset_mock()
        predictor.get_similar_past_failures(subtask)
        mock_loader.load_attempt_history.assert_called_once()
        mock_analyzer.find_similar_failures.assert_called_once_with(subtask, history)

@patch("prediction.BugPredictor")
def test_generate_subtask_checklist(MockPredictor, spec_dir, subtask):
    """Test the convenience function generate_subtask_checklist."""
    mock_predictor = MockPredictor.return_value
    mock_predictor.generate_checklist.return_value = MagicMock()
    mock_predictor.format_checklist_markdown.return_value = "markdown content"

    result = generate_subtask_checklist(spec_dir, subtask)

    MockPredictor.assert_called_once_with(spec_dir)
    mock_predictor.generate_checklist.assert_called_once_with(subtask)
    mock_predictor.format_checklist_markdown.assert_called_once_with(mock_predictor.generate_checklist.return_value)
    assert result == "markdown content"
