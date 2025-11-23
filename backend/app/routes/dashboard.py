from sqlalchemy.orm import Session
from sqlalchemy.sql import func as sql_func
from sqlalchemy import func, case, distinct, cast, String
from app.models import UserActivity, Word
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

def calculate_failed_dates(streak_dates, start_from="2025-08-01"):
    """Compute failed (non-streak) dates from start_from up to yesterday."""
    today = datetime.now().date()
    start_date = datetime.strptime(start_from, "%Y-%m-%d").date()

    # Convert streak dates to date objects
    streak_dates_dt = set([datetime.strptime(d, "%Y-%m-%d").date() for d in streak_dates])

    # All dates from start_date to yesterday
    all_days = [start_date + timedelta(days=i) for i in range((today - start_date).days)]

    # Failed dates = all days not in streaks
    failed_dates = [d.strftime("%Y-%m-%d") for d in all_days if d not in streak_dates_dt]

    #print(f"[DEBUG] Streak dates: {sorted(streak_dates_dt)}")
    #print(f"[DEBUG] Failed dates: {failed_dates}")

    return failed_dates

def calculate_rewards(db: Session, user_id: int):
    """
    Diamonds: +1 for each correctly spelled word, -2 for each wrong word.
    Rubies: will be implemented similarly for vocabulary later.
    """
    total_correct = db.query(func.count()).filter(
        UserActivity.user_id == user_id, UserActivity.is_correct == True
    ).scalar() or 0

    total_wrong = db.query(func.count()).filter(
        UserActivity.user_id == user_id, UserActivity.is_correct == False
    ).scalar() or 0
    #print('/n')
    #print("total_correct:", total_correct, "total_wrong:", total_wrong)
    # Diamond logic
    #diamonds = total_correct - (2 * total_wrong)
    diamonds = total_correct - ( total_wrong)
    diamonds = max(diamonds, 0)  # Ensure not negative

    # Placeholder for rubies (vocabulary)
    rubies = 0

    return diamonds, rubies

def get_dashboard_data(db: Session, user_id: int):
    """Return all dashboard data needed for frontend, safely handling None values."""
    from zoneinfo import ZoneInfo
    from datetime import timezone as dt_timezone
    
    eastern = ZoneInfo("America/New_York")
    
    # --- Fetch all activities and process in Python (most reliable) ---
    all_activities = (
        db.query(UserActivity)
        .filter(
            UserActivity.user_id == user_id,
            UserActivity.timestamp.isnot(None)
        )
        .all()
    )
    
    # Debug: Check if we have activities
    #print(f"[DEBUG] Total activities found: {len(all_activities)}")
    
    # --- Streak Dates (Green) - Distinct dates with at least one correct activity ---
    correct_dates_set = set()
    incorrect_dates_set = set()
    
    for activity in all_activities:
        if activity.timestamp:
            try:
                # Convert timestamp to Eastern timezone, then extract date
                if activity.timestamp.tzinfo is None:
                    # If naive, assume it's UTC and convert to Eastern
                    ts_eastern = activity.timestamp.replace(tzinfo=dt_timezone.utc).astimezone(eastern)
                else:
                    # If timezone-aware, convert to Eastern
                    ts_eastern = activity.timestamp.astimezone(eastern)
                
                # Extract date in Eastern timezone
                date_str = ts_eastern.date().strftime("%Y-%m-%d")
                
                if activity.is_correct:
                    correct_dates_set.add(date_str)
                    #print(f"[DEBUG] Added correct date: {date_str} (timestamp: {activity.timestamp}, is_correct: {activity.is_correct})")
                else:
                    incorrect_dates_set.add(date_str)
                    #print(f"[DEBUG] Added incorrect date: {date_str} (timestamp: {activity.timestamp}, is_correct: {activity.is_correct})")
            except Exception as e:
                #print(f"[ERROR] Failed to process timestamp {activity.timestamp}: {e}")
                continue
    
    streak_dates = sorted(list(correct_dates_set))
    
    # --- Failed Dates (Red) - Dates with only incorrect activities or no activities ---
    # Remove dates that have both correct and incorrect activities (they should be green)
    incorrect_dates_only = [d for d in sorted(incorrect_dates_set) if d not in streak_dates]
    
    # Also get dates with no activities
    failed_dates_from_calc = calculate_failed_dates(streak_dates, start_from="2025-08-01")
    
    # Combine: dates with only incorrect activities + dates with no activities
    failed_dates = sorted(list(set(failed_dates_from_calc + incorrect_dates_only)))
    
    # Debug output
    #print(f"[DEBUG] Streak dates (green): {streak_dates}")
    #print(f"[DEBUG] Failed dates count: {len(failed_dates)}")
    #print(f"[DEBUG] Incorrect dates only: {incorrect_dates_only}")
    #print(f"[DEBUG] Total correct activities: {sum(1 for a in all_activities if a.is_correct)}")
    #print(f"[DEBUG] Total incorrect activities: {sum(1 for a in all_activities if not a.is_correct)}")
    # --- Totals ---
    total_correct = (
        db.query(func.count())
        .filter(UserActivity.user_id == user_id, UserActivity.is_correct == True)
        .scalar() or 0
    )

    total_wrong = (
        db.query(func.count())
        .filter(UserActivity.user_id == user_id, UserActivity.is_correct == False)
        .scalar() or 0
    )

    total_words = db.query(Word).count() or 0

    # --- Accuracy ---
    accuracy = (
        round(total_correct / (total_correct + total_wrong) * 100, 2)
        if (total_correct + total_wrong) > 0
        else 0
    )

    # --- Mastered Words ---
    mastered_words = (
        db.query(func.count(func.distinct(UserActivity.word_id)))
        .filter(UserActivity.user_id == user_id, UserActivity.is_correct == True)
        .group_by(UserActivity.word_id)
        .having(func.count(UserActivity.word_id) >= 10)
        .all()
    )
    mastered_count = len(mastered_words)

    # --- Never Spelled Words ---
    attempted_words = (
        db.query(func.count(func.distinct(UserActivity.word_id)))
        .filter(UserActivity.user_id == user_id)
        .scalar() or 0
    )
    never_spelled = total_words - attempted_words

    # --- Last 10 Days Progress ---
    recent_data = (
        db.query(
            func.date(UserActivity.timestamp).label("day"),
            func.sum(case((UserActivity.is_correct == True, 1), else_=0)).label("correct"),
            func.sum(case((UserActivity.is_correct == False, 1), else_=0)).label("wrong"),
        )
        .filter(UserActivity.user_id == user_id)
        .group_by(func.date(UserActivity.timestamp))
        .order_by(func.date(UserActivity.timestamp).desc())
        .limit(10)
        .all()
    )

    # Format recent data safely
    days = [r.day.strftime("%Y-%m-%d") for r in recent_data if r.day is not None][::-1]
    correct_counts = [int(r.correct or 0) for r in recent_data if r.day is not None][::-1]
    wrong_counts = [int(r.wrong or 0) for r in recent_data if r.day is not None][::-1]
    accuracy_by_day = [
        round((r.correct / (r.correct + r.wrong) * 100), 2)
        if (r.correct + r.wrong) > 0 else 0
        for r in recent_data if r.day is not None
    ][::-1]

    # Distinct grade levels for dropdown
    grade_levels = [g[0] for g in db.query(distinct(Word.grade_level)).order_by(Word.grade_level).all()]

    # --- Rewards ---
    diamonds, rubies = calculate_rewards(db, user_id)

    # --- Return all data ---
    return {
        "streak_dates": streak_dates,
        "failed_dates": failed_dates,
        "accuracy": accuracy,
        "total_correct": total_correct,
        "total_wrong": total_wrong,
        "total_words": total_words,
        "never_spelled": never_spelled,
        "mastered": mastered_count,
        "days": days,
        "correct_counts": correct_counts,
        "wrong_counts": wrong_counts,
        "accuracy_by_day": accuracy_by_day,
        "grade_levels": grade_levels,
        "diamonds": diamonds,
        "rubies": rubies
    }