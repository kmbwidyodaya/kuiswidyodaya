from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone
from quiz.models import Question, QuizSession, SessionQuestion


class Command(BaseCommand):
    help = 'Creates a demo quiz session with 10 questions'

    def handle(self, *args, **options):
        questions_data = [
            ('Ibukota Indonesia adalah...', 'Surabaya', 'Jakarta', 'Bandung', 'Medan', 'B', 'Jakarta adalah ibukota negara Indonesia.'),
            ('Hasil dari 12 + 8 adalah...', '18', '20', '22', '24', 'B', '12 ditambah 8 menghasilkan 20.'),
            ('Planet terdekat dari Matahari adalah...', 'Venus', 'Mars', 'Merkurius', 'Bumi', 'C', 'Merkurius adalah planet terdekat dari Matahari.'),
            ('Jumlah hari dalam satu minggu adalah...', '5', '6', '7', '8', 'C', 'Satu minggu terdiri atas 7 hari.'),
            ('Bendera Indonesia memiliki warna...', 'Merah putih', 'Biru putih', 'Merah kuning', 'Hijau kuning', 'A', 'Bendera Indonesia berwarna merah dan putih.'),
            ('Hewan yang dikenal sebagai raja hutan adalah...', 'Gajah', 'Harimau', 'Singa', 'Beruang', 'C', 'Singa sering dijuluki raja hutan.'),
            ('Air membeku pada suhu sekitar...', '0 derajat C', '10 derajat C', '20 derajat C', '100 derajat C', 'A', 'Pada tekanan normal, air membeku pada 0 derajat Celsius.'),
            ('Alat untuk melihat benda sangat kecil adalah...', 'Teleskop', 'Mikroskop', 'Kamera', 'Kompas', 'B', 'Mikroskop digunakan untuk mengamati objek sangat kecil.'),
            ('Hari Kemerdekaan Indonesia diperingati setiap...', '17 Agustus', '1 Januari', '20 Mei', '10 November', 'A', 'Indonesia memproklamasikan kemerdekaan pada 17 Agustus 1945.'),
            ('Hasil dari 9 x 6 adalah...', '54', '45', '63', '48', 'A', '9 dikalikan 6 menghasilkan 54.'),
        ]
        created_count = 0
        for data in questions_data:
            text, a, b, c, d, correct, explanation = data
            question, created = Question.objects.get_or_create(
                text=text,
                defaults={
                    'option_a': a,
                    'option_b': b,
                    'option_c': c,
                    'option_d': d,
                    'correct_option': correct,
                    'explanation': explanation,
                },
            )
            if created:
                created_count += 1

        session = QuizSession.objects.filter(title='Kuis Widyodaya').order_by('-starts_at').first()
        if session and session.status != QuizSession.Status.FINISHED:
            pass
        else:
            session = QuizSession.objects.create(
                title='Kuis Widyodaya',
                starts_at=timezone.now() + timedelta(minutes=5),
                total_prize=500000,
                question_seconds=10,
                reveal_seconds=10,
            )
        SessionQuestion.objects.filter(session=session).delete()
        for index, question in enumerate(Question.objects.filter(text__in=[item[0] for item in questions_data]).order_by('pk'), start=1):
            SessionQuestion.objects.create(
                session=session,
                question=question,
                order=index,
                question_seconds=10,
                reveal_seconds=10,
            )
        self.stdout.write(self.style.SUCCESS(
            f'Sesi demo siap: {session.title} ({created_count} soal baru), mulai {session.starts_at}'
        ))
