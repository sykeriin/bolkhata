import importlib


def test_spoken_flow(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    from app import ledger, nlu
    importlib.reload(ledger)
    ledger.init_db(seed=False)

    def run(text, lang="hi"):
        return ledger.execute(nlu.parse(text), text, lang)

    assert run("रमेश को 200 रुपये उधार दिए")["created"] is True
    r = run("Ramesh ko 100 udhaar")  # Latin spelling finds the Devanagari account
    assert r["balance"] == 300
    assert run("रमेश ने 50 जमा किए")["balance"] == 250
    assert "250" in run("रमेश का कितना बाकी है")["reply"]
    assert run("galti hatao")["intent"] == "undo"
    assert run("रमेश का कितना बाकी है")["balance"] == 300
    # half-said command is completed by the next utterance
    assert run("सुनीता को उधार")["intent"] == "ask"
    assert run("400")["balance"] == 400
    rem = run("remind Sunita", "en")
    assert rem["action"]["type"] == "whatsapp" and "wa.me" in rem["action"]["url"]
    assert ledger.state()["total_due"] == 700
