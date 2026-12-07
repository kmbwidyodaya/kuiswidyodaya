import uuid
from django.db import models


class Question(models.Model):
    text = models.TextField()
    option_a = models.CharField(max_length=300)
    option_b = models.CharField(max_length=300)
    option_c = models.CharField(max_length=300)
    option_d = models.CharField(max_length=300)
    correct_option = models.CharField(max_length=1, choices=[('A', 'A'), ('B', 'B'), ('C', 'C'), ('D', 'D')])
    explanation = models.TextField(blank=True)

    def __str__(self):
        return self.text[:60]


class QuizSession(models.Model):
    class Status(models.TextChoices):
        SCHEDULED = 'SCHEDULED', 'Scheduled'
        LIVE = 'LIVE', 'Live'
        FINISHED = 'FINISHED', 'Finished'

    class Phase(models.TextChoices):
        LOBBY = 'LOBBY', 'Lobby - Menunggu sesi dimulai'
        QUESTION = 'QUESTION', 'Question - Menjawab soal'
        REVEAL = 'REVEAL', 'Reveal - Pembahasan jawaban'
        FINISHED = 'FINISHED', 'Finished - Kuis selesai'

    title = models.CharField(max_length=200)
    starts_at = models.DateTimeField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.SCHEDULED)
    phase = models.CharField(
        max_length=12,
        choices=Phase.choices,
        default=Phase.LOBBY,
        help_text='Fase diperbarui otomatis oleh jadwal kuis.',
    )
    phase_ends_at = models.DateTimeField(null=True, blank=True)
    current_question_index = models.PositiveIntegerField(default=0)
    question_seconds = models.PositiveIntegerField(
        default=10,
        help_text='Durasi default menjawab, digunakan jika durasi khusus soal dikosongkan.',
    )
    option_reveal_seconds = models.PositiveIntegerField(
        'Durasi tampil opsi (detik)',
        default=5,
        help_text='Opsi dibuka pada sisa waktu ini. Isi 0 agar opsi langsung tampil.',
    )
    reveal_seconds = models.PositiveIntegerField(
        default=10,
        help_text='Durasi default pembahasan, digunakan jika durasi khusus soal dikosongkan.',
    )
    total_prize = models.DecimalField(max_digits=20, decimal_places=0, default=0)
    prize_distributed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    questions = models.ManyToManyField(Question, through='SessionQuestion', related_name='sessions')

    def __str__(self):
        return self.title


class SessionQuestion(models.Model):
    session = models.ForeignKey(QuizSession, on_delete=models.CASCADE, related_name='session_questions')
    question = models.ForeignKey(Question, on_delete=models.CASCADE)
    order = models.PositiveIntegerField(default=0)
    question_seconds = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text='Opsional. Kosongkan untuk memakai Question seconds dari sesi.',
    )
    reveal_seconds = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text='Opsional. Kosongkan untuk memakai Reveal seconds dari sesi.',
    )

    class Meta:
        ordering = ('order',)
        constraints = [models.UniqueConstraint(fields=('session', 'order'), name='unique_session_question_order')]

    def save(self, *args, **kwargs):
        if self.pk is None and self.order == 0 and self.session_id:
            last_order = (
                SessionQuestion.objects.filter(session_id=self.session_id)
                .order_by('-order')
                .values_list('order', flat=True)
                .first()
            )
            if last_order is not None:
                self.order = last_order + 1
        super().save(*args, **kwargs)


class Participant(models.Model):
    class Status(models.TextChoices):
        ACTIVE = 'ACTIVE', 'Active'
        SPECTATOR = 'SPECTATOR', 'Spectator'

    session = models.ForeignKey(QuizSession, on_delete=models.CASCADE, related_name='participants')
    name = models.CharField(max_length=80)
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    joined_late = models.BooleanField(default=False)
    eliminated_on_question = models.PositiveIntegerField(null=True, blank=True)
    prize_earned = models.DecimalField(max_digits=20, decimal_places=0, default=0)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('session', 'name'), name='unique_participant_name_per_session')]


class Answer(models.Model):
    participant = models.ForeignKey(Participant, on_delete=models.CASCADE, related_name='answers')
    session_question = models.ForeignKey(SessionQuestion, on_delete=models.CASCADE)
    option = models.CharField(max_length=1)
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('participant', 'session_question'), name='unique_answer_per_question')]
