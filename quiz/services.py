from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_DOWN
from django.db import transaction
from django.db.models import Count, F, Q
from django.utils import timezone
from django.core.cache import cache
from .models import QuizSession, Participant, Answer


def eligible_winners(session):
    question_count = session.session_questions.count()
    if not question_count:
        return session.participants.none()
    return (
        session.participants.filter(
            status=Participant.Status.ACTIVE,
            joined_late=False,
        )
        .annotate(
            correct_answers=Count(
                'answers',
                filter=Q(
                    answers__session_question__session=session,
                    answers__option=F(
                        'answers__session_question__question__correct_option'
                    ),
                ),
            )
        )
        .filter(correct_answers=question_count)
    )


def distribute_prizes(session):
    winners = eligible_winners(session)
    winner_ids = list(winners.values_list('pk', flat=True))
    winners_count = len(winner_ids)
    questions = list(
        session.session_questions.select_related('question').order_by('order')
    )
    correct_options = {
        question.pk: question.question.correct_option
        for question in questions
    }
    correct_counts = defaultdict(int)
    answers_by_question = {}
    for participant_id, question_id, option in Answer.objects.filter(
        session_question__session=session
    ).values_list('participant_id', 'session_question_id', 'option'):
        answers_by_question[(participant_id, question_id)] = option
        if option == correct_options.get(question_id):
            correct_counts[participant_id] += 1

    participants = list(
        session.participants.only(
            'pk',
            'joined_late',
            'eliminated_on_question',
            'prize_earned',
        )
    )
    consolation_awards = {}
    for participant in participants:
        award = 0
        if (
            participant.pk not in winner_ids
            and not participant.joined_late
            and participant.eliminated_on_question
        ):
            eliminated_index = participant.eliminated_on_question - 1
            if eliminated_index < len(questions):
                eliminated_question = questions[eliminated_index]
                eliminated_answer = answers_by_question.get(
                    (participant.pk, eliminated_question.pk)
                )
                if (
                    eliminated_answer is not None
                    and eliminated_answer != eliminated_question.question.correct_option
                ):
                    award = correct_counts[participant.pk] * 10
        consolation_awards[participant.pk] = award

    equal_share = (
        (session.total_prize / Decimal(winners_count)).to_integral_value(rounding=ROUND_DOWN)
        if winners_count else Decimal('0')
    )
    expected_awards = {
        participant.pk: (
            equal_share
            if participant.pk in winner_ids
            else Decimal(consolation_awards[participant.pk])
        )
        for participant in participants
    }
    unqualified_active = (
        session.participants.filter(status=Participant.Status.ACTIVE)
        .exclude(pk__in=winner_ids)
    )

    if session.prize_distributed:
        has_outdated_award = any(
            participant.prize_earned != expected_awards[participant.pk]
            for participant in participants
        )
        if (
            not has_outdated_award
            and not unqualified_active.exists()
        ):
            return

    prize_updates = []
    for participant in participants:
        earned = expected_awards[participant.pk]
        if participant.prize_earned != earned:
            participant.prize_earned = earned
            prize_updates.append(participant)
    if prize_updates:
        Participant.objects.bulk_update(prize_updates, ['prize_earned'])
    unqualified_active.update(status=Participant.Status.SPECTATOR)
    if not session.prize_distributed:
        session.prize_distributed = True
        session.save(update_fields=['prize_distributed'])


def _session_needs_sync(session, now):
    if session.status == QuizSession.Status.FINISHED:
        return not session.prize_distributed
    if not session.session_questions.exists():
        return True
    if session.status == QuizSession.Status.LIVE and now < session.starts_at:
        return True
    if session.status == QuizSession.Status.SCHEDULED:
        return now >= session.starts_at
    if session.status == QuizSession.Status.LIVE:
        return not session.phase_ends_at or now >= session.phase_ends_at
    return False


def sync_session(session_id):
    session = QuizSession.objects.get(pk=session_id)
    if not _session_needs_sync(session, timezone.now()):
        return session
    return _sync_session_locked(session_id)


@transaction.atomic
def _sync_session_locked(session_id):
    session = QuizSession.objects.select_for_update().get(pk=session_id)
    now = timezone.now()
    if not _session_needs_sync(session, now):
        return session
    questions = list(session.session_questions.select_related('question').order_by('order'))

    # A session accidentally left LIVE before starts_at must remain scheduled.
    if session.status == QuizSession.Status.LIVE and now < session.starts_at:
        session.status = QuizSession.Status.SCHEDULED
        session.phase = QuizSession.Phase.LOBBY
        session.phase_ends_at = None
        session.save(update_fields=['status', 'phase', 'phase_ends_at'])

    if session.status != QuizSession.Status.FINISHED and now >= session.starts_at:
        if session.status == QuizSession.Status.SCHEDULED:
            session.status = QuizSession.Status.LIVE
            session.phase = QuizSession.Phase.QUESTION if questions else QuizSession.Phase.FINISHED
            session.current_question_index = 0
            if questions:
                sq = questions[0]
                duration = sq.question_seconds or session.question_seconds
                session.phase_ends_at = now + timedelta(seconds=duration)
        elif not session.phase_ends_at and questions:
            session.phase = QuizSession.Phase.QUESTION
            sq = questions[min(session.current_question_index, len(questions) - 1)]
            duration = sq.question_seconds or session.question_seconds
            session.phase_ends_at = now + timedelta(seconds=duration)

    if session.status == QuizSession.Status.FINISHED:
        session.phase = QuizSession.Phase.FINISHED
        distribute_prizes(session)
        cache.delete(f'quiz-status-{session.pk}')
        return session

    if not questions:
        session.status = QuizSession.Status.FINISHED
        session.phase = QuizSession.Phase.FINISHED
        session.save(update_fields=['status', 'phase'])
        distribute_prizes(session)
        return session

    if session.status == QuizSession.Status.SCHEDULED:
        session.save(update_fields=['status', 'phase'])
        return session

    if session.phase_ends_at and now >= session.phase_ends_at:
        if session.phase == QuizSession.Phase.QUESTION:
            session.phase = QuizSession.Phase.REVEAL
            sq = questions[session.current_question_index]
            active = session.participants.filter(status=Participant.Status.ACTIVE)
            correct_answers = Answer.objects.filter(
                session_question=sq,
                option=sq.question.correct_option,
                participant__status=Participant.Status.ACTIVE,
            ).values_list('participant_id', flat=True)
            correct_ids = set(correct_answers)
            for participant in active:
                if participant.pk not in correct_ids:
                    participant.status = Participant.Status.SPECTATOR
                    participant.eliminated_on_question = session.current_question_index + 1
                    participant.save(update_fields=['status', 'eliminated_on_question'])
            duration = sq.reveal_seconds or session.reveal_seconds
            session.phase_ends_at = now + timedelta(seconds=duration)
        elif session.phase == QuizSession.Phase.REVEAL:
            if session.current_question_index >= len(questions) - 1:
                session.status = QuizSession.Status.FINISHED
                session.phase = QuizSession.Phase.FINISHED
                session.phase_ends_at = now
                session.save(update_fields=['status', 'phase', 'phase_ends_at'])
                distribute_prizes(session)
            else:
                session.current_question_index += 1
                session.phase = QuizSession.Phase.QUESTION
                sq = questions[session.current_question_index]
                duration = sq.question_seconds or session.question_seconds
                session.phase_ends_at = now + timedelta(seconds=duration)

    session.save(update_fields=['status', 'phase', 'phase_ends_at', 'current_question_index'])
    cache.delete(f'quiz-status-{session.pk}')
    return session
