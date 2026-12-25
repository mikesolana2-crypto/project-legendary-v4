from app import main


def test_dashboard_withholds_malformed_probability_json(monkeypatch):
    monkeypatch.setattr(
        main,
        "dashboard_data",
        lambda _path: {
            "fixtures": [],
            "verification_queue": [],
            "predictions": [
                {"id": "bad-json", "probabilities_json": "{not-json"},
                {"id": "wrong-shape", "probabilities_json": '["not", "an", "object"]'},
                {"id": "valid", "probabilities_json": '{"home_win": 0.5}'},
            ],
        },
    )

    result = main.dashboard()

    assert result["predictions"][0]["probabilities"] == {}
    assert result["predictions"][0]["probabilities_valid"] is False
    assert result["predictions"][1]["probabilities"] == {}
    assert result["predictions"][1]["probabilities_valid"] is False
    assert result["predictions"][2]["probabilities"] == {"home_win": 0.5}
    assert result["predictions"][2]["probabilities_valid"] is True
