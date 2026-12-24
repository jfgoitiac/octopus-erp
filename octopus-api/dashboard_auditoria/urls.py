from django.urls import path

from .views import FeedbackDashboardView

urlpatterns = [
    path('feedback/', FeedbackDashboardView.as_view(), name='feedback-dashboard'),
]
