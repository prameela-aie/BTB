from sqlalchemy.orm import Session
from datetime import datetime, timedelta, timezone
import random
from app.models.word import Word, UserActivity


def fetch_spell_mastery_words(db: Session, grade_level: str = None):
    now = datetime.now(timezone.utc)
    ten_days_ago = now - timedelta(days=10)
    seven_days_ago = now - timedelta(days=7)

    # If no grade selected → use School Level
    effective_grade = grade_level if grade_level else "School Level"

    # Fetch activity
    user_activities = db.query(UserActivity).all()

    activity_by_word = {}
    for a in user_activities:
        activity_by_word.setdefault(a.word_id, []).append(a)

    # --- Categories ---------------------------------------------------------

    # 1. Misspelled in last 10 days
    misspelled_last_10 = [
        wid for wid, acts in activity_by_word.items()
        if any(not a.is_correct and a.timestamp and a.timestamp >= ten_days_ago for a in acts)
    ]

    # 2. Correct but older than 7 days
    correct_older_than_7 = [
        wid for wid, acts in activity_by_word.items()
        if any(a.is_correct and a.timestamp and a.timestamp <= seven_days_ago for a in acts)
    ]

    # 3. New words
    all_word_ids = {w.id for w in db.query(Word.id).all()}
    used_ids = set(misspelled_last_10 + correct_older_than_7)
    new_word_ids = list(all_word_ids - used_ids)

    # Grade-level filter helper
    def filter_grade(ids):
        return [
            w.id for w in db.query(Word)
                .filter(Word.id.in_(ids), Word.grade_level == effective_grade)
                .all()
        ]

    # Apply grade filtering
    misspelled_last_10 = filter_grade(misspelled_last_10)
    correct_older_than_7 = filter_grade(correct_older_than_7)
    new_word_ids = filter_grade(new_word_ids)

    # --- Selection Rules ----------------------------------------------------

    FINAL_TARGET = 25
    TARGET_MISSPELLED = 5
    TARGET_OLD = 5
    TARGET_NEW = 15

    selected_ids = []

    # 1. Misspelled
    selected_ids += random.sample(misspelled_last_10, min(TARGET_MISSPELLED, len(misspelled_last_10)))

    # 2. Old-correct
    selected_ids += random.sample(correct_older_than_7, min(TARGET_OLD, len(correct_older_than_7)))

    # 3. New words
    selected_ids += random.sample(new_word_ids, min(TARGET_NEW, len(new_word_ids)))

    # Fill up remaining slots using fallback priority
    deficit = FINAL_TARGET - len(selected_ids)

    fallback_order = [
        new_word_ids,
        misspelled_last_10,
        correct_older_than_7,
        list(all_word_ids)
    ]

    for pool in fallback_order:
        if deficit <= 0:
            break
        pool = list(set(pool) - set(selected_ids))
        if pool:
            selected_ids += random.sample(pool, min(deficit, len(pool)))
            deficit = FINAL_TARGET - len(selected_ids)

    # Fetch final word objects
    words = db.query(Word).filter(Word.id.in_(selected_ids)).all()

    # Shuffle the list to randomize order
    random.shuffle(words)
    
    return words
