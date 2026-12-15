import datetime
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Answer, Participant, Question, QuizSession, SessionQuestion
from .services import distribute_prizes, eligible_winners, sync_session
from .views import format_waiting_room_datetime


class NoAvailableSessionTests(TestCase):
    def test_homepage_shows_ended_screen_without_requesting_a_player_name(self):
        response = self.client.get('/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Kuis ini telah berakhir.')
        self.assertContains(response, 'Sampai jumpa di sesi selanjutnya!')
        self.assertContains(response, 'alt="Maskot Kuis Widyodaya"')
        self.assertNotContains(response, 'Masukkan nama pemain')
        self.assertFalse(Participant.objects.exists())


@override_settings(STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class ResetSessionAnswersAdminTests(TestCase):
    def setUp(self):
        admin_user = get_user_model().objects.create_superuser(
            username='admin',
            email='admin@example.com',
            password='test-password',
        )
        self.client.force_login(admin_user)
        self.session = QuizSession.objects.create(
            title='Kuis untuk direset',
            starts_at=timezone.now() - datetime.timedelta(minutes=5),
            status=QuizSession.Status.FINISHED,
            phase=QuizSession.Phase.FINISHED,
            phase_ends_at=timezone.now(),
            current_question_index=2,
            total_prize=Decimal('300'),
            prize_distributed=True,
        )
        question = Question.objects.create(
            text='Pertanyaan reset',
            option_a='A',
            option_b='B',
            option_c='C',
            option_d='D',
            correct_option='A',
        )
        session_question = SessionQuestion.objects.create(
            session=self.session,
            question=question,
            order=1,
        )
        participant = Participant.objects.create(
            session=self.session,
            name='Peserta Reset',
            status=Participant.Status.SPECTATOR,
            joined_late=True,
            eliminated_on_question=1,
            prize_earned=Decimal('300'),
        )
        Answer.objects.create(
            participant=participant,
            session_question=session_question,
            option='B',
        )

    def test_confirmed_action_resets_answers_participants_and_session(self):
        cache.set(f'quiz-status-{self.session.pk}', {'status': 'FINISHED'})
        changelist_url = reverse('admin:quiz_quizsession_changelist')
        action_data = {
            'action': 'reset_session_answers',
            '_selected_action': str(self.session.pk),
            'index': '0',
        }

        confirmation = self.client.post(changelist_url, action_data)

        self.assertEqual(confirmation.status_code, 200)
        self.assertContains(confirmation, 'Reset jawaban dan mulai ulang sesi')
        self.assertTrue(Answer.objects.filter(session_question__session=self.session).exists())

        response = self.client.post(
            changelist_url,
            {**action_data, 'confirm_reset': 'yes'},
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Answer.objects.filter(session_question__session=self.session).exists())
        participant = Participant.objects.get(session=self.session)
        self.assertEqual(participant.status, Participant.Status.ACTIVE)
        self.assertFalse(participant.joined_late)
        self.assertIsNone(participant.eliminated_on_question)
        self.assertEqual(participant.prize_earned, 0)
        self.session.refresh_from_db()
        self.assertEqual(self.session.status, QuizSession.Status.SCHEDULED)
        self.assertEqual(self.session.phase, QuizSession.Phase.LOBBY)
        self.assertIsNone(self.session.phase_ends_at)
        self.assertEqual(self.session.current_question_index, 0)
        self.assertFalse(self.session.prize_distributed)
        self.assertIsNone(cache.get(f'quiz-status-{self.session.pk}'))

    def test_action_refuses_multiple_selected_sessions(self):
        other_session = QuizSession.objects.create(
            title='Sesi lain',
            starts_at=timezone.now() + datetime.timedelta(minutes=5),
        )

        response = self.client.post(
            reverse('admin:quiz_quizsession_changelist'),
            {
                'action': 'reset_session_answers',
                '_selected_action': [str(self.session.pk), str(other_session.pk)],
                'index': '0',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(Answer.objects.filter(session_question__session=self.session).exists())


@override_settings(STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class ScheduledSessionTests(TestCase):
    def setUp(self):
        self.question = Question.objects.create(
            text='Ibukota Indonesia?',
            option_a='Surabaya',
            option_b='Jakarta',
            option_c='Bandung',
            option_d='Medan',
            correct_option='B',
            explanation='Jakarta adalah ibukota Indonesia.',
        )
        self.session = QuizSession.objects.create(
            title='Kuis Uji',
            starts_at=timezone.now() + datetime.timedelta(minutes=5),
            status=QuizSession.Status.SCHEDULED,
            question_seconds=10,
            reveal_seconds=10,
        )
        SessionQuestion.objects.create(
            session=self.session,
            question=self.question,
            order=1,
        )

    def test_more_than_twenty_four_hours_shows_waiting_room(self):
        future_start = timezone.now() + datetime.timedelta(days=2)
        future_start = future_start.replace(hour=18, minute=0, second=0, microsecond=0)
        self.session.starts_at = future_start
        self.session.save(update_fields=['starts_at'])

        response = self.client.get('/')

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'quiz/waiting_room.html')
        self.assertContains(response, 'Nantikan sesi Kuis Widyodaya selanjutnya')
        self.assertContains(response, format_waiting_room_datetime(future_start))
        self.assertContains(response, 'mascot-kuis-widyodaya-loading.png')

    def test_less_than_twenty_four_hours_shows_entry_form(self):
        response = self.client.get('/')

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'quiz/entry.html')
        self.assertContains(response, 'Masukkan nama pemain')

    def test_registration_is_not_available_more_than_twenty_four_hours(self):
        self.session.starts_at = timezone.now() + datetime.timedelta(days=2)
        self.session.save(update_fields=['starts_at'])

        response = self.client.post('/', {'name': 'Peserta Terlalu Awal'})

        self.assertTemplateUsed(response, 'quiz/waiting_room.html')
        self.assertFalse(
            Participant.objects.filter(
                session=self.session,
                name='Peserta Terlalu Awal',
            ).exists()
        )

    def test_join_before_start_is_active_and_stays_scheduled(self):
        response = self.client.post('/', {'name': 'Pemain Serentak'})

        self.assertEqual(response.status_code, 302)
        participant = Participant.objects.get(session=self.session, name='Pemain Serentak')
        self.assertEqual(participant.status, Participant.Status.ACTIVE)
        self.assertFalse(participant.joined_late)

        status = self.client.get(f'/api/session/{self.session.pk}/status/')
        payload = status.json()
        self.assertEqual(payload['status'], QuizSession.Status.SCHEDULED)
        self.assertEqual(payload['waiting_count'], 1)
        self.assertNotIn('question', payload)

    def test_syncing_unchanged_scheduled_session_does_not_take_a_write_lock(self):
        with patch('quiz.services._sync_session_locked', return_value=self.session) as locked_sync:
            session = sync_session(self.session.pk)

        self.assertEqual(session.status, QuizSession.Status.SCHEDULED)
        locked_sync.assert_not_called()

    def test_main_sekarang_joins_next_session_and_opens_its_lobby(self):
        self.client.post('/', {'name': 'Pemain Berikutnya'})

        response = self.client.post(f'/quiz/{self.session.pk}/join/')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], f'/quiz/{self.session.pk}/')
        participant = Participant.objects.get(session=self.session, name='Pemain Berikutnya')
        self.assertEqual(participant.status, Participant.Status.ACTIVE)
        self.assertFalse(participant.joined_late)

    def test_session_starts_as_question_phase_for_all_players(self):
        self.client.post('/', {'name': 'Pemain Serentak'})
        participant = Participant.objects.get(session=self.session, name='Pemain Serentak')

        self.session.starts_at = timezone.now() - datetime.timedelta(seconds=1)
        self.session.save(update_fields=['starts_at'])

        live = sync_session(self.session.pk)
        payload = self.client.get(f'/api/session/{self.session.pk}/status/').json()

        self.assertEqual(live.status, QuizSession.Status.LIVE)
        self.assertEqual(live.phase, 'QUESTION')
        self.assertEqual(payload['status'], QuizSession.Status.LIVE)
        self.assertEqual(payload['phase'], 'QUESTION')
        self.assertEqual(payload['question_number'], 1)
        participant.refresh_from_db()
        self.assertEqual(participant.status, Participant.Status.ACTIVE)

    def test_status_refreshes_server_time_when_payload_is_cached(self):
        status_url = f'/api/session/{self.session.pk}/status/'
        self.client.get(status_url)
        cached_payload = cache.get(f'quiz-status-{self.session.pk}')
        cached_payload['server_time'] = '2000-01-01T00:00:00+00:00'
        cache.set(f'quiz-status-{self.session.pk}', cached_payload, timeout=60)

        payload = self.client.get(status_url).json()

        self.assertGreater(
            datetime.datetime.fromisoformat(payload['server_time']),
            datetime.datetime.fromisoformat('2000-01-01T00:00:00+00:00'),
        )

    def test_status_reports_duration_of_current_question_or_reveal_phase(self):
        now = timezone.now()
        self.session.status = QuizSession.Status.LIVE
        self.session.phase = QuizSession.Phase.QUESTION
        self.session.starts_at = now - datetime.timedelta(seconds=1)
        self.session.phase_ends_at = now + datetime.timedelta(seconds=10)
        self.session.question_seconds = 12
        self.session.save()
        session_question = self.session.session_questions.get()
        session_question.question_seconds = 17
        session_question.reveal_seconds = 6
        session_question.save()
        cache.delete(f'quiz-status-{self.session.pk}')

        question_payload = self.client.get(
            f'/api/session/{self.session.pk}/status/'
        ).json()

        self.assertEqual(question_payload['phase_duration_seconds'], 17)

        self.session.phase = QuizSession.Phase.REVEAL
        self.session.phase_ends_at = now + datetime.timedelta(seconds=5)
        self.session.save(update_fields=['phase', 'phase_ends_at'])
        cache.delete(f'quiz-status-{self.session.pk}')

        reveal_payload = self.client.get(
            f'/api/session/{self.session.pk}/status/'
        ).json()

        self.assertEqual(reveal_payload['phase_duration_seconds'], 6)

    def test_new_question_order_appends_automatically_and_durations_are_optional(self):
        question = Question.objects.create(
            text='Hasil 2 + 2?',
            option_a='3',
            option_b='4',
            option_c='5',
            option_d='6',
            correct_option='B',
        )
        session_question = SessionQuestion.objects.create(
            session=self.session,
            question=question,
        )

        self.assertEqual(session_question.order, 2)
        self.assertIsNone(session_question.question_seconds)
        self.assertIsNone(session_question.reveal_seconds)

    def test_blank_question_duration_uses_session_default(self):
        self.session.starts_at = timezone.now() - datetime.timedelta(seconds=1)
        self.session.save(update_fields=['starts_at'])
        before_sync = timezone.now()

        live = sync_session(self.session.pk)

        remaining = (live.phase_ends_at - before_sync).total_seconds()
        self.assertAlmostEqual(remaining, self.session.question_seconds, delta=1)

    def test_options_and_answers_are_unavailable_until_reveal_window(self):
        now = timezone.now()
        self.session.status = QuizSession.Status.LIVE
        self.session.phase = 'QUESTION'
        self.session.starts_at = now - datetime.timedelta(seconds=1)
        self.session.phase_ends_at = now + datetime.timedelta(seconds=10)
        self.session.option_reveal_seconds = 5
        self.session.save()
        participant = Participant.objects.create(session=self.session, name='Pemain Opsi')
        client_session = self.client.session
        client_session['participant_token'] = str(participant.token)
        client_session.save()
        cache.delete(f'quiz-status-{self.session.pk}')

        payload = self.client.get(f'/api/session/{self.session.pk}/status/').json()
        self.assertFalse(payload['options_revealed'])
        self.assertNotIn('options', payload)

        response = self.client.post(
            f'/api/session/{self.session.pk}/answer/',
            {'option': 'B'},
        )
        self.assertEqual(response.status_code, 409)
        self.assertFalse(Answer.objects.filter(participant=participant).exists())

        self.session.phase_ends_at = timezone.now() + datetime.timedelta(seconds=4)
        self.session.save(update_fields=['phase_ends_at'])
        cache.delete(f'quiz-status-{self.session.pk}')
        payload = self.client.get(f'/api/session/{self.session.pk}/status/').json()
        self.assertTrue(payload['options_revealed'])
        self.assertEqual(payload['options']['B'], 'Jakarta')

        response = self.client.post(
            f'/api/session/{self.session.pk}/answer/',
            {'option': 'B'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Answer.objects.filter(participant=participant, option='B').exists())

    def test_zero_option_reveal_seconds_shows_options_immediately(self):
        self.session.status = QuizSession.Status.LIVE
        self.session.phase = 'QUESTION'
        self.session.starts_at = timezone.now() - datetime.timedelta(seconds=1)
        self.session.phase_ends_at = timezone.now() + datetime.timedelta(seconds=10)
        self.session.option_reveal_seconds = 0
        self.session.save()
        cache.delete(f'quiz-status-{self.session.pk}')

        payload = self.client.get(f'/api/session/{self.session.pk}/status/').json()

        self.assertTrue(payload['options_revealed'])
        self.assertEqual(payload['options']['B'], 'Jakarta')

    def test_spectator_status_distinguishes_wrong_answer_from_late_join(self):
        next_question = Question.objects.create(
            text='Hasil 2 + 2?',
            option_a='3',
            option_b='4',
            option_c='5',
            option_d='6',
            correct_option='B',
        )
        SessionQuestion.objects.create(session=self.session, question=next_question, order=2)
        self.session.status = QuizSession.Status.LIVE
        self.session.phase = 'QUESTION'
        self.session.current_question_index = 1
        self.session.starts_at = timezone.now() - datetime.timedelta(minutes=1)
        self.session.phase_ends_at = timezone.now() + datetime.timedelta(seconds=10)
        self.session.save()
        first_question = self.session.session_questions.get(order=1)
        wrong_player = Participant.objects.create(
            session=self.session,
            name='Jawab Salah',
            status=Participant.Status.SPECTATOR,
            eliminated_on_question=1,
        )
        Answer.objects.create(
            participant=wrong_player,
            session_question=first_question,
            option='A',
        )
        late_player = Participant.objects.create(
            session=self.session,
            name='Terlambat',
            status=Participant.Status.SPECTATOR,
            joined_late=True,
        )
        cache.delete(f'quiz-status-{self.session.pk}')

        client_session = self.client.session
        client_session['participant_token'] = str(wrong_player.token)
        client_session.save()
        wrong_payload = self.client.get(f'/api/session/{self.session.pk}/status/').json()
        self.assertTrue(wrong_payload['player']['eliminated_by_wrong_answer'])

        client_session = self.client.session
        client_session['participant_token'] = str(late_player.token)
        client_session.save()
        late_payload = self.client.get(f'/api/session/{self.session.pk}/status/').json()
        self.assertFalse(late_payload['player']['eliminated_by_wrong_answer'])

    def test_answer_correctness_is_only_returned_during_reveal(self):
        session_question = self.session.session_questions.get()
        self.client.post('/', {'name': 'Pemain Jawab'})
        participant = Participant.objects.get(session=self.session, name='Pemain Jawab')
        self.session.status = QuizSession.Status.LIVE
        self.session.phase = 'QUESTION'
        self.session.starts_at = timezone.now() - datetime.timedelta(seconds=1)
        self.session.phase_ends_at = timezone.now() + datetime.timedelta(seconds=10)
        self.session.save()
        Answer.objects.create(
            participant=participant,
            session_question=session_question,
            option='A',
        )
        cache.delete(f'quiz-status-{self.session.pk}')

        question_response = self.client.get(f'/api/session/{self.session.pk}/status/')
        question_player = question_response.json()['player']
        self.assertNotIn('correct_option', question_response.json())
        self.assertNotIn('answer_correct', question_player)

        self.session.phase = 'REVEAL'
        self.session.save(update_fields=['phase'])
        cache.delete(f'quiz-status-{self.session.pk}')
        reveal_response = self.client.get(f'/api/session/{self.session.pk}/status/')
        reveal_player = reveal_response.json()['player']
        self.assertIn('answer_correct', reveal_player, reveal_response.json())
        self.assertFalse(reveal_player['answer_correct'])

        Answer.objects.filter(participant=participant, session_question=session_question).update(option='B')
        cache.delete(f'quiz-status-{self.session.pk}')
        reveal_player = self.client.get(
            f'/api/session/{self.session.pk}/status/'
        ).json()['player']
        self.assertTrue(reveal_player['answer_correct'])


class PrizeDistributionTests(TestCase):
    def setUp(self):
        self.session = QuizSession.objects.create(
            title='Kuis Selesai',
            starts_at=timezone.now() - datetime.timedelta(minutes=1),
            status=QuizSession.Status.FINISHED,
            phase='FINISHED',
            total_prize=Decimal('1200000000'),
            prize_distributed=True,
        )
        self.questions = [
            Question.objects.create(
                text=f'Soal {index}?',
                option_a='Benar',
                option_b='Salah',
                option_c='Pilihan C',
                option_d='Pilihan D',
                correct_option='A',
            )
            for index in (1, 2)
        ]
        self.session_questions = [
            SessionQuestion.objects.create(
                session=self.session,
                question=question,
                order=index,
            )
            for index, question in enumerate(self.questions, start=1)
        ]
        self.winner = Participant.objects.create(
            session=self.session,
            name='Pemenang',
            status=Participant.Status.ACTIVE,
        )
        for session_question in self.session_questions:
            Answer.objects.create(
                participant=self.winner,
                session_question=session_question,
                option='A',
            )
        self.spectator = Participant.objects.create(
            session=self.session,
            name='Penonton',
            status=Participant.Status.SPECTATOR,
        )
        self.incomplete_player = Participant.objects.create(
            session=self.session,
            name='Belum Menjawab Semua',
            status=Participant.Status.ACTIVE,
        )
        Answer.objects.create(
            participant=self.incomplete_player,
            session_question=self.session_questions[0],
            option='B',
        )

    def test_only_players_answering_every_question_correctly_win(self):
        distribute_prizes(self.session)

        self.winner.refresh_from_db()
        self.spectator.refresh_from_db()
        self.incomplete_player.refresh_from_db()
        self.assertEqual(self.winner.prize_earned, Decimal('1200000000'))
        self.assertEqual(self.spectator.prize_earned, Decimal('0'))
        self.assertEqual(self.incomplete_player.prize_earned, Decimal('0'))
        self.assertEqual(self.incomplete_player.status, Participant.Status.SPECTATOR)
        self.assertEqual(list(eligible_winners(self.session)), [self.winner])

    def test_finished_status_counts_only_qualified_winners(self):
        response = self.client.get(f'/api/session/{self.session.pk}/status/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['winners_count'], 1)

    def test_integer_prize_is_split_by_rounding_each_winner_down(self):
        self.session.total_prize = Decimal('10')
        self.session.prize_distributed = False
        self.session.save(update_fields=['total_prize', 'prize_distributed'])
        additional_winners = [
            Participant.objects.create(
                session=self.session,
                name=f'Pemenang {index}',
                status=Participant.Status.ACTIVE,
            )
            for index in (2, 3)
        ]
        for participant in additional_winners:
            for session_question in self.session_questions:
                Answer.objects.create(
                    participant=participant,
                    session_question=session_question,
                    option='A',
                )

        distribute_prizes(self.session)

        for participant in [self.winner, *additional_winners]:
            participant.refresh_from_db()
            self.assertEqual(participant.prize_earned, Decimal('3'))
        self.assertEqual(
            sum(p.prize_earned for p in [self.winner, *additional_winners]),
            Decimal('9'),
        )

    def test_wrong_answer_player_gets_100_consolation_coins(self):
        self.incomplete_player.status = Participant.Status.SPECTATOR
        self.incomplete_player.eliminated_on_question = 2
        self.incomplete_player.save(update_fields=['status', 'eliminated_on_question'])
        Answer.objects.filter(
            participant=self.incomplete_player,
            session_question=self.session_questions[0],
        ).update(option='A')
        Answer.objects.create(
            participant=self.incomplete_player,
            session_question=self.session_questions[1],
            option='B',
        )

        distribute_prizes(self.session)

        self.incomplete_player.refresh_from_db()
        self.assertEqual(self.incomplete_player.prize_earned, Decimal('100'))

        client_session = self.client.session
        client_session['participant_token'] = str(self.incomplete_player.token)
        client_session.save()
        payload = self.client.get(f'/api/session/{self.session.pk}/status/').json()
        self.assertTrue(payload['player']['eliminated_by_wrong_answer'])
        self.assertTrue(payload['player']['eligible_for_consolation'])
        self.assertEqual(payload['player']['prize_earned'], '100')

    def test_player_who_does_not_answer_gets_100_consolation_coins(self):
        self.incomplete_player.status = Participant.Status.SPECTATOR
        self.incomplete_player.eliminated_on_question = 1
        self.incomplete_player.save(update_fields=['status', 'eliminated_on_question'])
        Answer.objects.filter(
            participant=self.incomplete_player,
        ).delete()

        distribute_prizes(self.session)

        self.incomplete_player.refresh_from_db()
        self.assertEqual(self.incomplete_player.prize_earned, Decimal('100'))

        client_session = self.client.session
        client_session['participant_token'] = str(self.incomplete_player.token)
        client_session.save()
        payload = self.client.get(f'/api/session/{self.session.pk}/status/').json()
        self.assertFalse(payload['player']['eliminated_by_wrong_answer'])
        self.assertTrue(payload['player']['eligible_for_consolation'])
        self.assertEqual(payload['player']['prize_earned'], '100')

    def test_late_participant_does_not_get_consolation(self):
        late_participant = Participant.objects.create(
            session=self.session,
            name='Peserta Terlambat',
            status=Participant.Status.SPECTATOR,
            joined_late=True,
            eliminated_on_question=2,
        )
        Answer.objects.create(
            participant=late_participant,
            session_question=self.session_questions[0],
            option='A',
        )
        Answer.objects.create(
            participant=late_participant,
            session_question=self.session_questions[1],
            option='B',
        )

        distribute_prizes(self.session)

        late_participant.refresh_from_db()
        self.assertEqual(late_participant.prize_earned, Decimal('0'))

        client_session = self.client.session
        client_session['participant_token'] = str(late_participant.token)
        client_session.save()
        payload = self.client.get(f'/api/session/{self.session.pk}/status/').json()
        self.assertFalse(payload['player']['eligible_for_consolation'])
        self.assertEqual(payload['player']['prize_earned'], '0')

    @override_settings(STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    })
    def test_cannot_join_a_finished_session(self):
        response = self.client.post('/', {'name': 'Pemain Terlambat'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Kuis ini telah berakhir.')
        self.assertFalse(Participant.objects.filter(name='Pemain Terlambat').exists())
