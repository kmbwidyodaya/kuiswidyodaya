from django.contrib import admin, messages
from django.core.cache import cache
from django.db import transaction
from django.template.response import TemplateResponse

from .models import Question, QuizSession, SessionQuestion, Participant, Answer


class SessionQuestionInline(admin.TabularInline):
    model = SessionQuestion
    extra = 0
    autocomplete_fields = ('question',)

    class Media:
        js = ('quiz/admin/sessionquestion_order.js',)


@admin.register(QuizSession)
class QuizSessionAdmin(admin.ModelAdmin):
    list_display = (
        'title',
        'starts_at',
        'status',
        'phase',
        'question_seconds',
        'option_reveal_seconds',
        'reveal_seconds',
        'total_prize',
    )
    list_filter = ('status',)
    inlines = (SessionQuestionInline,)
    actions = ('reset_session_answers',)

    @admin.action(description='Reset jawaban peserta dan mulai ulang sesi')
    def reset_session_answers(self, request, queryset):
        sessions = list(queryset)
        if len(sessions) != 1:
            self.message_user(
                request,
                'Pilih tepat satu sesi untuk direset.',
                level=messages.ERROR,
            )
            return None

        if request.POST.get('confirm_reset') != 'yes':
            return TemplateResponse(
                request,
                'admin/quiz/quizsession/reset_session_answers_confirmation.html',
                {
                    **self.admin_site.each_context(request),
                    'action_index': request.POST.get('index', '0'),
                    'action_name': 'reset_session_answers',
                    'queryset': sessions,
                    'title': 'Konfirmasi reset jawaban peserta',
                },
            )

        session = sessions[0]
        with transaction.atomic():
            Answer.objects.filter(session_question__session=session).delete()
            Participant.objects.filter(session=session).update(
                status=Participant.Status.ACTIVE,
                joined_late=False,
                eliminated_on_question=None,
                prize_earned=0,
            )
            QuizSession.objects.filter(pk=session.pk).update(
                status=QuizSession.Status.SCHEDULED,
                phase=QuizSession.Phase.LOBBY,
                phase_ends_at=None,
                current_question_index=0,
                prize_distributed=False,
            )

        cache.delete(f'quiz-status-{session.pk}')
        self.message_user(
            request,
            f'Jawaban peserta pada sesi "{session.title}" telah direset; sesi siap dimulai ulang.',
            level=messages.SUCCESS,
        )


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    search_fields = ('text',)
    list_display = ('text', 'correct_option')


@admin.register(Participant)
class ParticipantAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'session',
        'status',
        'joined_late',
        'prize_earned',
    )
    list_filter = ('session', 'status')

# Register your models here.
