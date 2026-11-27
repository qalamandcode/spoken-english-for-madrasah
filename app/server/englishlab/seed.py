"""First-run reference data: Arabic terms for the Arabic voice, the English-voice
pronunciation lexicon, and the English help text. Only inserts rows that are missing,
so the admin's edits are kept."""
from __future__ import annotations

from . import db

# Vowelled Arabic given to SILMA in place of each term (phase0/arabic_terms.py).
ARABIC = {
    "Assalamu alaikum": "السَّلَامُ عَلَيْكُمْ", "Wa alaikum assalam": "وَعَلَيْكُمُ السَّلَامُ",
    "madrasah": "مَدْرَسَة", "Quran": "قُرْآن", "Hadith": "حَدِيث", "ustadh": "أُسْتَاذ",
    "masjid": "مَسْجِد", "salah": "صَلَاة", "Fajr": "فَجْر", "Zuhr": "ظُهْر", "Asr": "عَصْر",
    "Maghrib": "مَغْرِب", "Isha": "عِشَاء", "Jumuah": "جُمُعَة", "Ramadan": "رَمَضَان",
    "Eid ul Fitr": "عِيدُ الْفِطْر", "Eid ul Adha": "عِيدُ الْأَضْحَى", "Hajj": "حَجّ",
    "Umrah": "عُمْرَة", "Insha Allah": "إِنْ شَاءَ اللَّهُ", "Alhamdulillah": "الْحَمْدُ لِلَّهِ",
    "Subhan Allah": "سُبْحَانَ اللَّهِ", "Mashallah": "مَا شَاءَ اللَّهُ", "Bismillah": "بِسْمِ اللَّهِ",
    "Jazak Allah khair": "جَزَاكَ اللَّهُ خَيْرًا", "Sunnah": "سُنَّة", "wudu": "وُضُوء",
    "dua": "دُعَاء", "Dawah": "دَعْوَة", "Tafsir": "تَفْسِير",
}

# English voice: spelling A (British-Muslim English) from phase0/lexicon.py, Kokoro IPA.
LEXICON = {
    "Assalamu alaikum": "ɐsˌalˈɑːmuː ɐlˈaɪkʊm", "Wa alaikum assalam": "wˌa ɐlˈaɪkʊm ɐsːalˈɑːm",
    "madrasah": "mˈædɹəsə", "Quran": "kʊɹˈɑːn", "Hadith": "hɐdˈiːθ", "ustadh": "ʊstˈɑːð",
    "masjid": "mˈʌsdʒɪd", "salah": "sɐlˈɑː", "Fajr": "fˈʌdʒəɹ", "Zuhr": "zˈʊhəɹ", "Asr": "ˈʌsəɹ",
    "Maghrib": "mˈʌɡɹɪb", "Isha": "ɪʃˈɑː", "Jumuah": "dʒˈʊmʊɑː", "Ramadan": "ɹˌʌmɐdˈɑːn",
    "Eid ul Fitr": "ˈiːd ʊl fˈɪtəɹ", "Eid ul Adha": "ˈiːd ʊl ˈʌdhɑː", "Hajj": "hˈædʒ",
    "Umrah": "ˈʊmɹɑː", "Insha Allah": "ˌɪnʃɑː ɐlˈɑː", "Alhamdulillah": "ˌʌlhʌmdʊlɪlˈɑː",
    "Subhan Allah": "sˌʊbhɑːn ɐlˈɑː", "Mashallah": "mˌɑːʃɐlˈɑː", "Bismillah": "bˌɪsmɪlˈɑː",
    "Jazak Allah khair": "dʒˌæzɐkɐlˈɑː kˈaɪɹ", "Sunnah": "sˈʊnɑː", "wudu": "wʊdˈuː",
    "dua": "dʊˈɑː", "Dawah": "dˈɑːwɑː", "Tafsir": "tɐfsˈiːɹ",
}

# Help text keys and their English text. Other languages are filled in by the admin
# (Admin → Help text) when the madrasah provides translations.
HELP_EN = {
    "login": "Type the first letters of your name, choose your name, then pick your date of birth.",
    "dashboard": "Here you see how much you have practised. Choose Lessons to start.",
    "lesson": "Press Play to hear a sentence. Then press Record and say it the same way.",
    "practice": "1. Press Play and listen. 2. Press Record and say the sentence. 3. Press Stop. Amber words were not clear. Red words were not heard.",
    "highlights": "Amber means the app was not sure it heard the word clearly. Red means it did not hear the word. Try again as many times as you like.",
    "no_speech": "We could not hear you. Check that the microphone is plugged in and close to your mouth.",
    "mic_check": "Choose your microphone, press Record, say your name, then listen. If you hear nothing, check the cable and the volume.",
    "mic_trouble": "No sound? 1. Check the headset is plugged into the right socket. 2. Choose another microphone in the list. 3. Ask your teacher.",
    "roleplay": "The app speaks the other person's lines. When the microphone pulses, say your line.",
    "revise": "Your lines are hidden. Say them from memory. Press Show line if you need help.",
    "listen": "Listen to the whole conversation. Follow the words as they light up.",
    "video": "Record yourself, watch without sound, write notes, listen with eyes closed, then record again.",
    "feedback": "Your teacher's comments are here. You can reply, and record the sentence again.",
    "recordings": "All your recordings. Play, compare two, export, or delete (your teacher can bring it back).",
    "voice": "Choose the instructor's voice. The Arabic voice says Arabic words properly.",
}


def run() -> None:
    with db.tx() as c:
        for term, ar in ARABIC.items():
            db.run("INSERT OR IGNORE INTO arabic_term(term, arabic) VALUES (:t, :a)", c, t=term, a=ar)
        for w, ph in LEXICON.items():
            db.run("INSERT OR IGNORE INTO tts_lexicon(word, respell) VALUES (:w, :p)", c, w=w, p=ph)
        for k, t in HELP_EN.items():
            db.run("INSERT OR IGNORE INTO help_text(key, lang, text) VALUES (:k, 'en', :t)", c, k=k, t=t)
        if not db.scalar("SELECT 1 FROM category WHERE name = 'Final review'", c):
            o = (db.scalar("SELECT MAX(ord) FROM category", c) or 0) + 1000
            db.run("INSERT INTO category(name, ord) VALUES ('Final review', :o)", c, o=o)
