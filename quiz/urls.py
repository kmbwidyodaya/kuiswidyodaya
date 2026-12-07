from django.urls import path
from . import views

app_name = 'quiz'

urlpatterns = [
    path('', views.entry, name='entry'),
    path('quiz/<int:session_id>/', views.play, name='play'),
    path('quiz/<int:session_id>/join/', views.join_session, name='join'),
    path('api/session/<int:session_id>/status/', views.status, name='status'),
    path('api/session/<int:session_id>/answer/', views.submit_answer, name='answer'),
]
