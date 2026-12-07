from django.contrib import admin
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
