from datetime import timedelta
from decimal import Decimal, ROUND_DOWN
from django.core.cache import cache
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import QuizSession, Participant, Answer
from .services import eligible_winners, sync_session


def nearest_session():
    now = timezone.now()
    live = QuizSession.objects.filter(
        status=QuizSession.Status.LIVE,
        starts_at__lte=now,
    ).order_by('starts_at').first()
    if live:
        return live
    overdue = QuizSession.objects.filter(
        status=QuizSession.Status.SCHEDULED,
        starts_at__lte=now,
    ).order_by('-starts_at').first()
    if overdue:
        return overdue
    upcoming = QuizSession.objects.filter(
        status=QuizSession.Status.SCHEDULED,
        starts_at__gte=now,
    ).order_by('starts_at').first()
    if upcoming:
        return upcoming
    return None


def format_waiting_room_datetime(starts_at):
    local_starts_at = timezone.localtime(starts_at)
    month_names = (
        'Januari',
        'Februari',
        'Maret',
        'April',
        'Mei',
        'Juni',
        'Juli',
        'Agustus',
        'September',
        'Oktober',
        'November',
        'Desember',
    )
    return (
        f'{local_starts_at.day} {month_names[local_starts_at.month - 1]} '
        f'{local_starts_at.year}, {local_starts_at:%H:%M} WIB'
    )


def entry(request):
    session = nearest_session()
    if session:
        session = sync_session(session.pk)
        if session.status == QuizSession.Status.FINISHED:
            session = nearest_session()
            if session:
                session = sync_session(session.pk)

    if not session:
        return render(request, 'quiz/ended.html')

    if (
        session.status == QuizSession.Status.SCHEDULED
        and session.starts_at - timezone.now() > timedelta(hours=24)
    ):
        return render(request, 'quiz/waiting_room.html', {
            'session': session,
            'waiting_room_datetime': format_waiting_room_datetime(session.starts_at),
        })

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        if not name:
            return render(request, 'quiz/entry.html', {'error': 'Nama pemain wajib diisi.'})
        if len(name) > 80:
            return render(request, 'quiz/entry.html', {'error': 'Nama maksimal 80 karakter.'})
        session = sync_session(session.pk)
        if session.status == QuizSession.Status.FINISHED:
            return render(
                request,
                'quiz/entry.html',
                {'error': 'Sesi kuis ini sudah selesai. Silakan tunggu sesi berikutnya.'},
            )
        participant, created = Participant.objects.get_or_create(
            session=session,
            name=name,
            defaults={
                'status': Participant.Status.SPECTATOR if session.status == QuizSession.Status.LIVE else Participant.Status.ACTIVE,
                'joined_late': session.status == QuizSession.Status.LIVE,
            },
        )
        if not created and session.status == QuizSession.Status.SCHEDULED:
            participant.status = Participant.Status.ACTIVE
            participant.joined_late = False
            participant.save(update_fields=['status', 'joined_late'])
        elif not created and session.status == QuizSession.Status.LIVE:
            if participant.joined_late or (participant.joined_at and participant.joined_at >= session.starts_at):
                participant.status = Participant.Status.SPECTATOR
                participant.joined_late = True
                participant.save(update_fields=['status', 'joined_late'])
        request.session['participant_token'] = str(participant.token)
        request.session['participant_name'] = participant.name
        return redirect('quiz:play', session_id=session.pk)
    return render(request, 'quiz/entry.html')


def play(request, session_id):
    session = get_object_or_404(QuizSession, pk=session_id)
    sync_session(session.pk)
    token = request.session.get('participant_token')
    participant = Participant.objects.filter(session=session, token=token).first() if token else None
    if not participant:
        return redirect('quiz:entry')
    return render(request, 'quiz/play.html', {'session': session, 'participant': participant})


@require_POST
@transaction.atomic
def join_session(request, session_id):
    session = QuizSession.objects.select_for_update().get(pk=session_id)
    session = sync_session(session.pk)
    name = request.session.get('participant_name', '').strip()
    if (
        not name
        or len(name) > 80
        or session.status == QuizSession.Status.FINISHED
        or (
            session.status == QuizSession.Status.SCHEDULED
            and session.starts_at - timezone.now() > timedelta(hours=24)
        )
    ):
        return redirect('quiz:entry')

    participant, created = Participant.objects.get_or_create(
        session=session,
        name=name,
        defaults={
            'status': Participant.Status.SPECTATOR if session.status == QuizSession.Status.LIVE else Participant.Status.ACTIVE,
            'joined_late': session.status == QuizSession.Status.LIVE,
        },
    )
    if (
        not created
        and session.status == QuizSession.Status.LIVE
        and (participant.joined_late or participant.joined_at >= session.starts_at)
    ):
        participant.status = Participant.Status.SPECTATOR
        participant.joined_late = True
        participant.save(update_fields=['status', 'joined_late'])

    request.session['participant_token'] = str(participant.token)
    request.session['participant_name'] = participant.name
    return redirect('quiz:play', session_id=session.pk)


def status(request, session_id):
    session = get_object_or_404(QuizSession, pk=session_id)
    session = sync_session(session.pk)
    token = request.session.get('participant_token')
    participant = Participant.objects.filter(session=session, token=token).first() if token else None
    winner_ids = (
        set(eligible_winners(session).values_list('pk', flat=True))
        if session.status == QuizSession.Status.FINISHED else set()
    )

    payload = cache.get(f'quiz-status-{session.pk}')
    if payload is None:
        active_count = session.participants.filter(status=Participant.Status.ACTIVE).count()
        payload = {
            'session_id': session.pk,
            'title': session.title,
            'status': session.status,
            'phase': session.phase,
            'current_question_index': session.current_question_index,
            'phase_ends_at': session.phase_ends_at.isoformat() if session.phase_ends_at else None,
            'phase_duration_seconds': None,
            'starts_at': session.starts_at.isoformat(),
            'option_reveal_seconds': session.option_reveal_seconds,
            'total_prize': str(session.total_prize),
            'active_count': active_count,
            'waiting_count': active_count if session.status == QuizSession.Status.SCHEDULED else 0,
            'potential_prize': str(
                (session.total_prize / active_count).quantize(Decimal('1'), rounding=ROUND_DOWN)
                if active_count else Decimal('0')
            ),
            'total_players': session.participants.count(),
            'winners_count': len(winner_ids),
        }
        sq = session.session_questions.select_related('question').order_by('order')
        questions = list(sq)
        if questions and session.status != QuizSession.Status.SCHEDULED:
            index = min(session.current_question_index, len(questions) - 1)
            current_session_question = questions[index]
            current = current_session_question.question
            if session.phase == QuizSession.Phase.QUESTION:
                payload['phase_duration_seconds'] = (
                    current_session_question.question_seconds or session.question_seconds
                )
            elif session.phase == QuizSession.Phase.REVEAL:
                payload['phase_duration_seconds'] = (
                    current_session_question.reveal_seconds or session.reveal_seconds
                )
            payload.update({
                'question_number': index + 1,
                'question_total': len(questions),
                'question': current.text,
            })
            options_revealed = (
                session.phase != QuizSession.Phase.QUESTION
                or session.option_reveal_seconds == 0
                or not session.phase_ends_at
                or (session.phase_ends_at - timezone.now()).total_seconds() <= session.option_reveal_seconds
            )
            payload['options_revealed'] = options_revealed
            if options_revealed:
                payload['options'] = {
                    'A': current.option_a,
                    'B': current.option_b,
                    'C': current.option_c,
                    'D': current.option_d,
                }
            if session.phase == QuizSession.Phase.REVEAL or session.status == QuizSession.Status.FINISHED:
                payload.update({
                    'correct_option': current.correct_option,
                    'explanation': current.explanation,
                })
        next_session = QuizSession.objects.filter(
            starts_at__gt=session.starts_at,
            status__in=(QuizSession.Status.SCHEDULED, QuizSession.Status.LIVE),
        ).order_by('starts_at').first()
        payload['next_session'] = {
            'id': next_session.pk,
            'title': next_session.title,
            'starts_at': next_session.starts_at.isoformat(),
        } if next_session else None
        cache.set(f'quiz-status-{session.pk}', payload, timeout=1)

    personal = {
        'name': participant.name if participant else None,
        'status': participant.status if participant else None,
        'joined_late': participant.joined_late if participant else False,
        'eliminated_on_question': participant.eliminated_on_question if participant else None,
        'eligible_for_consolation': bool(
            participant
            and not participant.joined_late
            and participant.eliminated_on_question
        ),
        'eliminated_by_wrong_answer': False,
        'prize_earned': str(participant.prize_earned) if participant else '0',
        'is_winner': participant.pk in winner_ids if participant else False,
    }
    if participant:
        sq = session.session_questions.order_by('order')
        if participant.eliminated_on_question and not participant.joined_late:
            eliminated_index = participant.eliminated_on_question - 1
            if eliminated_index < sq.count():
                eliminated_question = sq.select_related('question')[eliminated_index]
                eliminated_answer = Answer.objects.filter(
                    participant=participant,
                    session_question=eliminated_question,
                ).first()
                personal['eliminated_by_wrong_answer'] = bool(
                    eliminated_answer
                    and eliminated_answer.option != eliminated_question.question.correct_option
                )
        if session.status != QuizSession.Status.SCHEDULED and sq.count():
            index = min(session.current_question_index, sq.count() - 1)
            current = sq[index]
            answer = Answer.objects.filter(participant=participant, session_question=current).first()
            personal['answer'] = answer.option if answer else None
            if answer and (session.phase == QuizSession.Phase.REVEAL or session.status == QuizSession.Status.FINISHED):
                personal['answer_correct'] = answer.option == current.question.correct_option
    payload = payload.copy()
    payload['server_time'] = timezone.now().isoformat()
    payload['player'] = personal
    return JsonResponse(payload)


@require_POST
@transaction.atomic
def submit_answer(request, session_id):
    session = QuizSession.objects.select_for_update().get(pk=session_id)
    session = sync_session(session.pk)
    token = request.session.get('participant_token')
    participant = Participant.objects.select_for_update().filter(session=session, token=token).first()
    if not participant or participant.status != Participant.Status.ACTIVE:
        return JsonResponse({'detail': 'Hanya pemain aktif yang bisa menjawab.'}, status=403)
    if session.status != QuizSession.Status.LIVE or session.phase != QuizSession.Phase.QUESTION:
        return JsonResponse({'detail': 'Waktu menjawab sudah ditutup.'}, status=409)
    if timezone.now() > session.phase_ends_at + timedelta(seconds=2):
        return JsonResponse({'detail': 'Waktu menjawab sudah lewat.'}, status=409)

    option = request.POST.get('option', '').upper()
    if option not in ('A', 'B', 'C', 'D'):
        import json
        try:
            body = json.loads(request.body or '{}')
            option = str(body.get('option', '')).upper()
        except Exception:
            pass
    if option not in ('A', 'B', 'C', 'D'):
        return JsonResponse({'detail': 'Pilihan tidak valid.'}, status=400)

    questions = session.session_questions.select_related('question').order_by('order')
    if not questions.exists():
        return JsonResponse({'detail': 'Sesi belum memiliki soal.'}, status=409)
    sq = questions[session.current_question_index]
    if (
        session.option_reveal_seconds > 0
        and (session.phase_ends_at - timezone.now()).total_seconds() > session.option_reveal_seconds
    ):
        return JsonResponse({'detail': 'Pilihan jawaban belum dibuka.'}, status=409)
    answer, created = Answer.objects.get_or_create(
        participant=participant,
        session_question=sq,
        defaults={'option': option},
    )
    if not created:
        return JsonResponse({'detail': 'Jawaban sudah dikirim.'}, status=409)
    cache.delete(f'quiz-status-{session.pk}')
    return JsonResponse({'ok': True, 'answer': option})
