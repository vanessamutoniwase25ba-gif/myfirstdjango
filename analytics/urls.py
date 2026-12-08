from django.urls import path

from . import views

app_name = "analytics"

urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("signup/", views.signup_view, name="signup"),
    path("logout/", views.logout_view, name="logout"),
    path("", views.overview_view, name="overview"),
    path("customers/", views.customers_view, name="customers"),
    path("accounts/", views.accounts_view, name="accounts"),
    path("transactions/", views.transactions_view, name="transactions"),
    path("loans/", views.loans_view, name="loans"),
    path("insights/", views.insights_view, name="insights"),
    path("export/segments.csv", views.export_segment_summary_csv, name="export_segments"),
    path("api/summary/", views.api_summary, name="api_summary"),
]
