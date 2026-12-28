import pytest

from app.plugins.base import PluginError
from app.plugins.calculator_plugin import safe_calculate
from app.plugins.intent import detect_plugin_intent


@pytest.mark.parametrize(
    ("utterance", "expected"),
    [
        # Banglish spoken operators
        ("25 jog 17", 42),
        ("hisab koro 50 jog 30 koto", 80),
        ("100 biyog 35 koto hoy", 65),
        ("100 biog 25", 75),
        ("100 bad 20", 80),
        ("12 gun 5 bolo", 60),
        ("12 into 5", 60),
        ("100 vag 4", 25),
        ("100 bhag 8", 12.5),
        ("10 bhagshesh 3", 1),
        ("10 gun 5 jog 2", 52),
        ("2 point 5 jog 1 point 5", 4),
        ("2 doshomik 5 gun 4", 10),
        # Banglish preposition order
        ("10 ar 20 jog koro", 30),
        ("10 er sathe 20 jog", 30),
        ("100 theke 25 biyog koro", 75),
        ("12 ke 5 diye gun", 60),
        ("100 ke 4 diye vag dao", 25),
        # Bangla script (precomposed + decomposed nukta forms)
        ("\u09eb\u09e6 \u099c\u09cb\u0997 \u09e9\u09e6 \u0995\u09a4?", 80),
        ("\u09e7\u09e6\u09e6 \u09ac\u09bf\u09df\u09cb\u0997 \u09e8\u09eb \u0995\u09a4?", 75),
        ("\u09e7\u09e6\u09e6 \u09ac\u09bf\u09af\u09bc\u09cb\u0997 \u09e8\u09eb \u0995\u09a4?", 75),
        ("\u09e7\u09e8 \u0997\u09c1\u09a3 \u09eb \u0995\u09a4?", 60),
        ("\u09e7\u09e8 \u0997\u09c1\u09a8 \u09eb", 60),
        ("\u09e7\u09e6\u09e6 \u09ad\u09be\u0997 \u09ea \u0995\u09a4?", 25),
        ("\u09e7\u09e6 \u09ad\u09be\u0997\u09b6\u09c7\u09b7 \u09e9 \u0995\u09a4?", 1),
        ("\u09e8 \u09a6\u09b6\u09ae\u09bf\u0995 \u09eb \u099c\u09cb\u0997 \u09e9", 5.5),
        ("\u09b9\u09bf\u09b8\u09be\u09ac \u0995\u09b0\u09cb \u09e7\u09e6\u09e6 \u09a5\u09c7\u0995\u09c7 \u09e8\u09eb \u09ac\u09bf\u09af\u09bc\u09cb\u0997", 75),
        ("\u09e7\u09e8 \u0995\u09c7 \u09eb \u09a6\u09bf\u09af\u09bc\u09c7 \u0997\u09c1\u09a3", 60),
        ("\u09e7\u09e6\u09e6 \u0995\u09c7 \u09ea \u09a6\u09bf\u09af\u09bc\u09c7 \u09ad\u09be\u0997", 25),
        # Percentages (EN, Banglish, BN)
        ("15% of 200", 30),
        ("calculate 12.5 percent of 400", 50),
        ("200 er 15% koto", 30),
        ("1,000 takar 15 percent koto?", 150),
        ("\u09e8\u09e6\u09e6 \u098f\u09b0 \u09e7\u09eb \u09b6\u09a4\u09be\u0982\u09b6 \u0995\u09a4?", 30),
        ("\u09e8\u09e6\u09e6 \u098f\u09b0 \u09e7\u09eb \u09aa\u09be\u09b0\u09cd\u09b8\u09c7\u09a8\u09cd\u099f \u0995\u09a4?", 30),
        ("\u09e8\u09e6\u09e6 \u098f\u09b0 \u09b6\u09a4\u0995\u09b0\u09be \u09e7\u09eb \u09ad\u09be\u0997", 30),
        ("1000 + 15%", 1150),
        ("1000 - 20%", 800),
        ("1000 jog 15%", 1150),
        ("1000 biyog 20%", 800),
        ("20% off 1000", 800),
        ("20% discount on 1000", 800),
        ("1000 er 20% discount koto?", 800),
        ("1000 takar 20% char", 800),
        ("\u09e7\u09e6\u09e6\u09e6 \u099f\u09be\u0995\u09be\u09b0 \u09e8\u09e6% \u099b\u09be\u09a1\u09bc \u0995\u09a4?", 800),
        ("\u09e7\u09e6\u09e6\u09e6 \u09a5\u09c7\u0995\u09c7 \u09e8\u09e6% \u0995\u09ae", 800),
        ("15% more than 200", 230),
        ("1000 er 15% beshi", 1150),
        ("500 er sathe 10% jog", 550),
        ("100 + 15% of 200", 130),
        ("1000 + 15% * 2", 1000.3),
        ("500 * 10%", 50),
        ("15% + 25%", 0.4),
        ("What is 15 percent?", 0.15),
        ("25 is what percent of 200", 12.5),
        ("what percent of 200 is 25", 12.5),
        ("200 er moddhe 25 koto percent", 12.5),
        # Modulo preserved when % sits between two numbers
        ("10 % 3", 1),
    ],
)
def test_spoken_math_and_percentage_intents(utterance: str, expected: int | float) -> None:
    intent = detect_plugin_intent(utterance)
    assert intent is not None, f"Expected calculator intent for: {utterance!r}"
    assert intent.plugin_name == "calculator"
    assert safe_calculate(intent.arguments["expression"]) == expected


def test_math_false_positives_and_safety() -> None:
    for non_math in (
        "amar phone 20 percent charge",
        "I got 85 percent in math",
        "100 taka dao",
        "is this bad?",
        "20% off",
        "2026-12-28",
        "1000 er 20% komla",
        "1 " + "+ 10% " * 10,
    ):
        assert detect_plugin_intent(non_math) is None, f"Should ignore: {non_math!r}"

    div_zero = detect_plugin_intent("what percent of 0 is 5")
    assert div_zero is not None and div_zero.plugin_name == "calculator"
    with pytest.raises(PluginError, match="zero"):
        safe_calculate(div_zero.arguments["expression"])
