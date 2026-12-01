import pytest

from app.nlu import parse

CASES = [
    ("Ramesh ko 200 rupaye udhaar diye", "credit", "Ramesh", 200),
    ("Ramesh ne 150 wapas kiye", "payment", "Ramesh", 150),
    ("Ramesh se 150 mile", "payment", "Ramesh", 150),
    ("Ramesh ne 500 ka saman liya", "credit", "Ramesh", 500),
    ("Ramesh ne 200 diye", "payment", "Ramesh", 200),
    ("Received 300 from Sunita", "payment", "Sunita", 300),
    ("Sunita took 300 on credit", "credit", "Sunita", 300),
    ("How much does Ramesh owe", "balance", "Ramesh", None),
    ("Ramesh ka kitna baaki hai", "balance", "Ramesh", None),
    ("Ramesh ka hisaab bata do", "balance", "Ramesh", None),
    ("Kul kitna udhaar baaki hai", "total", None, None),
    ("aaj ka hisaab", "today", None, None),
    ("Today's summary", "today", None, None),
    ("Ramesh ko yaad dilao", "remind", "Ramesh", None),
    ("galti ho gayi", "undo", None, None),
    ("रमेश को दो सौ रुपये उधार दिए", "credit", "रमेश", 200),
    ("रमेश ने 150 रुपये वापस किए", "payment", "रमेश", 150),
    ("सुनीता का कितना बाकी है", "balance", "सुनीता", None),
    ("कुल कितना बाकी है", "total", None, None),
    ("मोहन भैया ने ढाई सौ का सामान लिया", "credit", "मोहन भैया", 250),
    ("शर्मा जी से डेढ़ हज़ार जमा", "payment", "शर्मा जी", 1500),
    ("साढ़े तीन सौ रुपये गुप्ता जी के खाते में लिखो", "credit", "गुप्ता जी", 350),
    ("Sharma ji ne do hazaar paanch sau chukaye", "payment", "Sharma ji", 2500),
    ("Pappu ko ₹1,250 udhaar", "credit", "Pappu", 1250),
    ("सुनीता को याद दिलाओ", "remind", "सुनीता", None),
    # English payments must not become new udhaar, and the verb must not leak into the name
    ("rom deposited three hundred", "payment", "rom", 300),
    ("Ramesh repaid 200", "payment", "Ramesh", 200),
    ("Sita settled 500", "payment", "Sita", 500),
    ("Rom gave 300", "payment", "Rom", 300),
    ("I gave Mohan 200", "credit", "Mohan", 200),
    ("Mohan bought 200 worth of rice", "credit", "Mohan", 200),
    ("Mohan borrowed 200", "credit", "Mohan", 200),
    # a bare hundred or thousand is still an amount
    ("मोहन ने सौ रुपये जमा किए", "payment", "मोहन", 100),
    ("Ramesh ko hazar rupaye udhaar", "credit", "Ramesh", 1000),
]


@pytest.mark.parametrize("text,intent,name,amount", CASES)
def test_parse(text, intent, name, amount):
    p = parse(text)
    assert p.intent == intent
    assert p.name == name
    assert p.amount == amount


def test_phone():
    p = parse("सलमान का नंबर 98765 43210 है")
    assert p.intent == "phone" and p.phone == "9876543210" and p.name == "सलमान"
