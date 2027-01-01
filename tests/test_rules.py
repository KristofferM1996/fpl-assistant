import pytest

from fpl.documents import load, parse
from fpl.evaluate import check_answers, load_questions, places, share
from fpl.search import KeywordIndex, LocalEmbedder, SearchIndex, combine, words
from fpl.tools import Tools


def test_a_document_becomes_sections_with_addresses():
    [first, second] = parse("travel", "# Travel\n\n## Trains and flights\n\nOne.\n\nTwo.\n\n## Hotels\n\nThree.\n")
    assert (first.source, first.title) == ("travel#trains-and-flights", "Travel: Trains and flights")
    assert first.paragraphs == ("One.", "Two.")
    assert second.text == "Three."


@pytest.mark.parametrize(
    "text", ["No title\n## A\n\nb", "# T\n\nLost text\n\n## A\n\nb", "# T\n\n## Empty\n\n## A\n\nb"]
)
def test_text_that_would_get_lost_is_refused(text):
    with pytest.raises(ValueError):
        parse("x", text)


def test_two_sections_with_the_same_address_are_refused(tmp_path):
    (tmp_path / "a.md").write_text("# T\n\n## Same\n\nb\n\n## Same\n\nc\n", encoding="utf-8")
    with pytest.raises(ValueError, match="a#same"):
        load(tmp_path)


def test_rare_words_count_more_than_common_ones():
    scores = KeywordIndex(["office office chair", "office desk", "office flagpole"]).scores("office flagpole")
    assert scores.argmax() == 2


def test_a_section_high_on_both_lists_wins():
    assert combine([1, 2, 3], [2, 3, 1])[0] == 2


def test_keyword_search_leaves_out_sections_without_a_match(tools):
    assert tools.rules.search("xylophone", method="keywords") == []


def test_every_test_question_points_to_a_real_section():
    assert {q["source"] for q in load_questions()["answerable"]} <= {s.source for s in load()}


def test_the_real_model_finds_the_right_section():
    """Uses the real model, so a change that makes the search worse fails here."""
    found = places(SearchIndex(load(), LocalEmbedder()), load_questions()["answerable"], "vectors")
    assert share(found, 4) >= 0.85


def test_answers_are_checked_against_the_sources():
    class Reply:
        def __init__(self, *sources):
            self.sources = [(s, "quote") for s in sources]

    questions = {"answerable": [{"question": "a", "source": "x#y"}], "unanswerable": ["b", "c"]}
    replies = {"a": Reply("x#y"), "b": Reply(), "c": Reply("x#y")}
    result = check_answers(questions, replies.get, 5)
    assert "2 of 3 as expected" in result
    assert "WRONG  c" in result


def test_the_model_is_only_loaded_for_rule_searches(make, monkeypatch):
    def load_model():
        raise AssertionError("the model was loaded")

    monkeypatch.setattr("fpl.search.LocalEmbedder", load_model)
    tools = Tools(make().database, load())
    assert tools.suggest_transfers()["suggestions"] is not None
    with pytest.raises(AssertionError, match="was loaded"):
        tools.search_rules("wildcard")


def test_one_goal_and_two_goals_are_the_same_word():
    assert words("Goals for the clubs") == words("goal club") == ["goal", "club"]
    assert words("press pass") == ["press", "pass"]
