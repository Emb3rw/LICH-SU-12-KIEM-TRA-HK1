
# answer_engine/detector.py

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional


# =========================================================
# 1. CONFIGURATION
# =========================================================

DEFAULT_MARKERS = {
    "*": "asterisk",
    "✓": "check",
    "✔": "check",
    "☑": "checkbox",
    "[x]": "bracket_x",
    "[✓]": "bracket_check",
}

STYLE_FIELDS = [
    "bold",
    "italic",
    "underline",
    "color",
    "highlight",
]


# =========================================================
# 2. DATA MODELS
# =========================================================

@dataclass
class Option:
    """
    Một phương án hoặc một mệnh đề Đúng/Sai.

    key: A, B, C, D hoặc a, b, c, d
    text: Nội dung phương án
    markers: Các ký hiệu đã được extractor nhận diện
    style: Định dạng của phương án
    """

    key: str
    text: str

    markers: list[str] = field(default_factory=list)

    style: dict[str, Any] = field(default_factory=dict)


@dataclass
class Question:
    """
    Câu hỏi đã được chuẩn hóa từ PDF hoặc DOCX.
    """

    question_id: str
    question_type: str

    options: list[Option]

    # question_type:
    # - multiple_choice
    # - true_false


# =========================================================
# 3. RESULT MODEL
# =========================================================

@dataclass
class DetectionResult:
    question_id: str

    status: str
    method: str

    candidates: list[str]

    final_answer: list[str]

    confidence: float

    ai_used: bool

    evidence: list[dict[str, Any]]

    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "question_id": self.question_id,
            "status": self.status,
            "method": self.method,
            "candidates": self.candidates,
            "final_answer": self.final_answer,
            "confidence": self.confidence,
            "ai_used": self.ai_used,
            "evidence": self.evidence,
            "message": self.message,
        }


# =========================================================
# 4. ANSWER DETECTOR
# =========================================================

class AnswerDetector:

    def __init__(
        self,
        custom_markers: Optional[dict[str, str]] = None,
    ):

        self.markers = DEFAULT_MARKERS.copy()

        if custom_markers:
            self.markers.update(custom_markers)

    # -----------------------------------------------------
    # A. DETECT EXPLICIT MARKERS
    # -----------------------------------------------------

    def detect_markers(
        self,
        question: Question,
    ) -> dict[str, list[dict[str, str]]]:

        detected = {}

        for option in question.options:

            found = []

            # Markers provided by document extractor
            for marker in option.markers:

                marker = marker.strip()

                if marker in self.markers:

                    found.append({
                        "symbol": marker,
                        "type": self.markers[marker],
                    })

            # Detect markers at the beginning of option text.
            # Example: "* A. Answer"
            # Example: "✓ B. Answer"

            text = option.text.strip()

            for symbol, marker_type in self.markers.items():

                pattern = (
                    r"^\s*"
                    + re.escape(symbol)
                    + r"(?=\s|[A-Za-z0-9.)])"
                )

                if re.search(pattern, text):

                    item = {
                        "symbol": symbol,
                        "type": marker_type,
                    }

                    if item not in found:
                        found.append(item)

            if found:
                detected[option.key] = found

        return detected

    # -----------------------------------------------------
    # B. DETECT FORMATTING DIFFERENCES
    # -----------------------------------------------------

    def detect_formatting(
        self,
        question: Question,
    ) -> tuple[list[str], list[dict[str, Any]]]:

        options = question.options

        if len(options) < 2:
            return [], []

        candidates = set()
        evidence = []

        for field_name in STYLE_FIELDS:

            values = {}

            for option in options:

                value = option.style.get(field_name)

                # Missing information must not be interpreted
                # as False or as a default formatting value.
                if value is not None:
                    values[option.key] = value

            # Need enough known values to compare reliably.
            if len(values) != len(options):
                continue

            unique_values = set(
                str(value).lower()
                for value in values.values()
            )

            # All options have the same formatting.
            if len(unique_values) < 2:
                continue

            # Find formatting values that occur only once.
            for option_key, value in values.items():

                same_value_count = sum(
                    1 for other_value in values.values()
                    if str(other_value).lower()
                    == str(value).lower()
                )

                if same_value_count == 1:

                    candidates.add(option_key)

                    evidence.append({
                        "type": "formatting",
                        "field": field_name,
                        "target": option_key,
                        "value": value,
                        "description": (
                            f"Option {option_key} has a "
                            f"distinctive {field_name} value"
                        ),
                    })

        return sorted(candidates), evidence

    # -----------------------------------------------------
    # C. BUILD RESULT
    # -----------------------------------------------------

    def _result(
        self,
        question: Question,
        status: str,
        method: str,
        candidates: list[str],
        final_answer: list[str],
        confidence: float,
        evidence: list[dict[str, Any]],
        message: str,
    ) -> DetectionResult:

        return DetectionResult(
            question_id=question.question_id,
            status=status,
            method=method,
            candidates=candidates,
            final_answer=final_answer,
            confidence=confidence,
            ai_used=False,
            evidence=evidence,
            message=message,
        )

    # -----------------------------------------------------
    # D. MAIN DETECTION PIPELINE
    # -----------------------------------------------------

    def detect(
        self,
        question: Question,
    ) -> DetectionResult:

        if not question.options:

            return self._result(
                question=question,
                status="invalid",
                method="none",
                candidates=[],
                final_answer=[],
                confidence=0.0,
                evidence=[],
                message="Question has no options.",
            )

        if question.question_type not in (
            "multiple_choice",
            "true_false",
        ):

            return self._result(
                question=question,
                status="invalid",
                method="none",
                candidates=[],
                final_answer=[],
                confidence=0.0,
                evidence=[],
                message="Unsupported question type.",
            )

        # =================================================
        # STEP 1: EXPLICIT MARKERS
        # =================================================

        marker_results = self.detect_markers(question)

        marker_candidates = sorted(marker_results.keys())

        if marker_candidates:

            marker_evidence = []

            for key, markers in marker_results.items():

                for marker in markers:

                    marker_evidence.append({
                        "type": "explicit_marker",
                        "target": key,
                        "symbol": marker["symbol"],
                        "marker_type": marker["type"],
                    })

            # True/False:
            # Each marked statement is True.
            # Each unmarked statement is False.
            # Multiple True statements are allowed.

            if question.question_type == "true_false":

                answers = []

                for option in question.options:

                    answers.append({
                        "statement": option.key,
                        "answer": option.key in marker_candidates,
                    })

                return self._result(
                    question=question,
                    status="auto_accepted",
                    method="explicit_marker",
                    candidates=marker_candidates,
                    final_answer=answers,
                    confidence=0.99,
                    evidence=marker_evidence,
                    message=(
                        "True/False answers were determined "
                        "from explicit markers."
                    ),
                )

            # Multiple choice:
            # Exactly one marked option is accepted.
            if len(marker_candidates) == 1:

                return self._result(
                    question=question,
                    status="auto_accepted",
                    method="explicit_marker",
                    candidates=marker_candidates,
                    final_answer=marker_candidates,
                    confidence=0.99,
                    evidence=marker_evidence,
                    message="One explicit answer marker found.",
                )

            # More than one marked option is a conflict.
            return self._result(
                question=question,
                status="needs_review",
                method="marker_conflict",
                candidates=marker_candidates,
                final_answer=[],
                confidence=0.0,
                evidence=marker_evidence,
                message=(
                    "Multiple options contain explicit markers. "
                    "Send this question to Gemini or human review."
                ),
            )

        # =================================================
        # STEP 2: FORMATTING DIFFERENCES
        # =================================================

        formatting_candidates, formatting_evidence = (
            self.detect_formatting(question)
        )

        if formatting_candidates:

            if question.question_type == "true_false":

                answers = []

                for option in question.options:

                    answers.append({
                        "statement": option.key,
                        "answer": (
                            option.key in formatting_candidates
                        ),
                    })

                # Formatting evidence is less reliable than
                # an explicit answer marker.
                if len(formatting_candidates) == 1:

                    return self._result(
                        question=question,
                        status="needs_review",
                        method="formatting",
                        candidates=formatting_candidates,
                        final_answer=answers,
                        confidence=0.75,
                        evidence=formatting_evidence,
                        message=(
                            "A distinctive formatting pattern "
                            "was found. Review before publishing."
                        ),
                    )

                return self._result(
                    question=question,
                    status="needs_review",
                    method="formatting_conflict",
                    candidates=formatting_candidates,
                    final_answer=[],
                    confidence=0.0,
                    evidence=formatting_evidence,
                    message=(
                        "Multiple statements have distinctive "
                        "formatting. Manual or AI review required."
                    ),
                )

            if len(formatting_candidates) == 1:

                return self._result(
                    question=question,
                    status="needs_review",
                    method="formatting",
                    candidates=formatting_candidates,
                    final_answer=formatting_candidates,
                    confidence=0.75,
                    evidence=formatting_evidence,
                    message=(
                        "One option has distinctive formatting. "
                        "Review before publishing."
                    ),
                )

            return self._result(
                question=question,
                status="needs_review",
                method="formatting_conflict",
                candidates=formatting_candidates,
                final_answer=[],
                confidence=0.0,
                evidence=formatting_evidence,
                message=(
                    "Multiple options have distinctive formatting. "
                    "Send to Gemini or human review."
                ),
            )

        # =================================================
        # STEP 3: NO RELIABLE EVIDENCE
        # =================================================

        return self._result(
            question=question,
            status="needs_review",
            method="no_evidence",
            candidates=[],
            final_answer=[],
            confidence=0.0,
            evidence=[],
            message=(
                "No explicit marker or reliable formatting "
                "difference was found."
            ),
        )


# =========================================================
# 5. CONVENIENCE FUNCTION
# =========================================================

def detect_answer(
    question_data: dict[str, Any],
) -> dict[str, Any]:

    options = [
        Option(
            key=item["key"],
            text=item["text"],
            markers=item.get("markers", []),
            style=item.get("style", {}),
        )
        for item in question_data["options"]
    ]

    question = Question(
        question_id=question_data["question_id"],
        question_type=question_data["question_type"],
        options=options,
    )

    detector = AnswerDetector()

    return detector.detect(question).to_dict()
