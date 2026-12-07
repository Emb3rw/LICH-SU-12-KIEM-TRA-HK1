
from answer_engine.detector import detect_answer


def create_question(options, question_type="multiple_choice"):
    return {
        "question_id": "TEST001",
        "question_type": question_type,
        "options": options
    }


def create_option(key, marker=None, style=None):
    return {
        "key": key,
        "text": f"Option {key}",
        "markers": [marker] if marker else [],
        "style": style or {
            "bold": False,
            "italic": False,
            "underline": False,
            "color": "#000000",
            "highlight": None
        }
    }


# TEST 1: One explicit marker
def test_explicit_marker():

    data = create_question([
        create_option("A"),
        create_option("B", "*"),
        create_option("C"),
        create_option("D"),
    ])

    result = detect_answer(data)

    assert result["status"] == "auto_accepted"
    assert result["final_answer"] == ["B"]


# TEST 2: Multiple explicit markers
def test_marker_conflict():

    data = create_question([
        create_option("A", "*"),
        create_option("B", "✓"),
        create_option("C"),
        create_option("D"),
    ])

    result = detect_answer(data)

    assert result["status"] == "needs_review"
    assert result["method"] == "marker_conflict"


# TEST 3: Bold difference
def test_bold_detection():

    data = create_question([
        create_option("A", style={"bold": False}),
        create_option("B", style={"bold": True}),
        create_option("C", style={"bold": False}),
        create_option("D", style={"bold": False}),
    ])

    result = detect_answer(data)

    assert result["method"] == "formatting"
    assert result["candidates"] == ["B"]
    assert result["status"] == "needs_review"


# TEST 4: Color difference
def test_color_detection():

    data = create_question([
        create_option("A", style={"color": "#000000"}),
        create_option("B", style={"color": "#FF0000"}),
        create_option("C", style={"color": "#000000"}),
        create_option("D", style={"color": "#000000"}),
    ])

    result = detect_answer(data)

    assert result["candidates"] == ["B"]
    assert result["method"] == "formatting"


# TEST 5: No evidence
def test_no_evidence():

    data = create_question([
        create_option("A"),
        create_option("B"),
        create_option("C"),
        create_option("D"),
    ])

    result = detect_answer(data)

    assert result["status"] == "needs_review"
    assert result["method"] == "no_evidence"


# TEST 6: True/False
def test_true_false():

    data = create_question([
        create_option("a", "*"),
        create_option("b"),
        create_option("c", "✓"),
        create_option("d"),
    ], question_type="true_false")

    result = detect_answer(data)

    assert result["status"] == "auto_accepted"

    assert result["final_answer"] == [
        {"statement": "a", "answer": True},
        {"statement": "b", "answer": False},
        {"statement": "c", "answer": True},
        {"statement": "d", "answer": False},
    ]
