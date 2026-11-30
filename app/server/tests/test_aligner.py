from englishlab.speech.aligner import check, word_timings


def hw(text, prob=0.95):
    return [{"word": w, "prob": prob, "start": 0, "end": 0} for w in text.split()]


def st(r):
    return [(w.word, w.status) for w in r.words]


def test_exact_sentence_all_clear():
    r = check("My name is Yusuf. I am a student here.", hw("My name is Yusuf. I am a student here."))
    assert all(w.status == "clear" for w in r.words)
    assert [w.word for w in r.words][-1] == "here."


def test_greeting_variants_clear_both_display_words():
    r = check("Wa alaikum assalam. Welcome to our madrasah.", hw("Walaikum salam, welcome to our madrasa."))
    assert all(w.status == "clear" for w in r.words), st(r)


def test_contraction_display_word():
    r = check("I'm a student.", hw("I am a student"))
    assert st(r) == [("I'm", "clear"), ("a", "clear"), ("student.", "clear")]


def test_name_slot():
    r = check("My name is {NAME}.", hw("My name is Abdul Rahman"))
    assert all(w.status == "clear" for w in r.words), st(r)


def test_missed_and_wrong_are_not_heard():
    r = check("No, this is my third year.", hw("No this is first year"))
    d = dict(st(r))
    assert d["my"] == "not_heard" and d["third"] == "not_heard"


def test_low_probability_unclear_and_threshold_setting():
    heard = [{"word": "Please", "prob": .9}, {"word": "come", "prob": .4}, {"word": "with", "prob": .9},
             {"word": "me", "prob": .9}]
    assert ("come", "unclear") in st(check("Please come with me.", heard))
    assert ("come", "clear") in st(check("Please come with me.", heard, prob_ok=0.35))


def test_no_speech():
    r = check("Please come with me.", [])
    assert r.no_speech and all(w.status == "not_heard" for w in r.words)


def test_no_score_anywhere():
    r = check("Please come.", hw("Please come"))
    assert not hasattr(r, "score")


def test_word_timings_aligned_and_fallback():
    heard = [{"word": "Welcome", "prob": .9, "start": 0.1, "end": 0.5},
             {"word": "to", "prob": .9, "start": 0.5, "end": 0.6},
             {"word": "our", "prob": .9, "start": 0.6, "end": 0.8},
             {"word": "madrasa", "prob": .9, "start": 0.8, "end": 1.4}]
    t, ok = word_timings("Welcome to our madrasah.", heard, 1500)
    assert ok and t[0] == ["Welcome", 100, 500] and t[3][2] == 1400
    t, ok = word_timings("Welcome to our madrasah.", [], 1000)
    assert not ok and t[0][1] == 0 and t[-1][2] == 1000
    assert all(a[2] <= b[1] + 1 for a, b in zip(t, t[1:]))
