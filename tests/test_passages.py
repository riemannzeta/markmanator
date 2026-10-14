from markmanator.segment.passages import claim_passages, split_spec


def test_numbered_paragraphs():
    text = "[0001] First   paragraph.\n[0002] Second\nline.\n[0003]   "
    df = split_spec(text, "US123")
    assert df["passage_id"].tolist() == ["US123:p0001", "US123:p0002"]
    assert df["text"].tolist() == ["First paragraph.", "Second line."]


def test_blank_line_fallback():
    df = split_spec("Alpha.\n\nBeta.\n\n\n", "US9")
    assert df["passage_id"].tolist() == ["US9:b0001", "US9:b0002"]


def test_claims():
    df = claim_passages(["1. A widget.", "2. The widget of claim 1."], "US9")
    assert df["passage_id"].tolist() == ["US9:c001", "US9:c002"]
